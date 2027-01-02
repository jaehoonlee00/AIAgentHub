"""구성요소를 열고 uvicorn 하나로 요청을 받는다."""

import logging
import signal
import socket

import httpx2
import uvicorn

from .app import create_app
from .config import Settings
from .identity import Identity, LoginIdentity, from_header
from .jwks import SigningKeys
from .ledger import CONNECT_SECONDS, DECIDE_SECONDS, Ledger
from .policy import Policy
from .record import ApprovalLog
from .trail import Sources, Trails

logger = logging.getLogger("aiagenthub_approvals.server")

# 받은 승인은 실행 서비스의 답까지 기다린 뒤 결과를 적고 끝낸다.
SHUTDOWN_SECONDS = int(DECIDE_SECONDS) + 5


async def serve(settings: Settings, records: ApprovalLog, host: str, port: int) -> None:
    # 포트를 먼저 연다. 이미 도는 프로세스가 있으면 여기서 끝난다.
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.create_server((host, port), family=family) as listener:
        # 세션의 프록시 설정을 타지 않는다. 다른 곳으로 돌리는 답(3xx)도 따라가지 않는다.
        # 전체 시간은 부르는 쪽이 건다(policy.py, ledger.py). 여기서는 연결만 짧게 건다.
        timeout = httpx2.Timeout(None, connect=CONNECT_SECONDS)
        async with httpx2.AsyncClient(trust_env=False, timeout=timeout) as http:
            identify: Identity = from_header
            if settings.oidc is not None:
                keys = SigningKeys(http, settings.oidc.jwks_url)
                identify = LoginIdentity(settings.oidc.issuer, keys)
            app = create_app(
                identify,
                Policy(http, settings.policy_url),
                Ledger(http, settings.writer_url),
                records,
                Trails(
                    Sources(
                        audit=settings.audit_log,
                        decisions=settings.decision_log,
                        approvals=settings.approval_log,
                    )
                ),
            )
            config = uvicorn.Config(
                app,
                lifespan="off",
                log_config=None,
                access_log=False,
                server_header=False,
                timeout_graceful_shutdown=SHUTDOWN_SECONDS,
            )
            # uvicorn은 멈춘 뒤 받은 신호를 원래 처리기로 다시 보낸다. 기본 처리기면 그 자리에서
            # 프로세스가 끝나 연결을 닫지 못하고 멈췄다는 로그도 남기지 못한다.
            for number in (signal.SIGINT, signal.SIGTERM):
                signal.signal(number, lambda *_: None)
            bound_host, bound_port = listener.getsockname()[:2]
            logger.info("service.started", extra={"host": bound_host, "port": bound_port})
            await uvicorn.Server(config).serve(sockets=[listener])
    logger.info("service.stopped")
