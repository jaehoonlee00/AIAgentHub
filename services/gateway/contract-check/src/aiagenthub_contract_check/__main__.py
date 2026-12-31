import argparse
import asyncio
import logging
import os
import signal
import sys

import grpc
from aiagenthub_context import (
    ContextDirectoryError,
    InvalidPackagesError,
    default_bindings,
    load_packages,
)

from . import config, ext_mcp_pb2_grpc, logs
from .controls import ControlsError, check_against_contracts, load_controls
from .lookup import LedgerLookup
from .policy import OpaPolicy
from .record import DecisionLog
from .rules import GatewayConfig, GatewayConfigError
from .service import ContractChecker, contracts_by_tool

logger = logging.getLogger("aiagenthub_contract_check")

SHUTDOWN_SECONDS = 3
MAX_REQUEST_BYTES = 256 * 1024


class StartupRefused(Exception):
    """이유를 이미 로그에 남겼다. 뜨지 않는다."""


def build(settings: config.Settings) -> ContractChecker:
    """패키지와 allow 규칙을 읽어 검사기를 만든다.

    읽지 못하면 계약의 로그를 남기고 StartupRefused를 낸다.
    """
    try:
        packages = load_packages(settings.packages_dir)
    except ContextDirectoryError:
        logger.error("config.invalid", extra={"variable": "CONTEXT_PACKAGES_DIR"})
        raise StartupRefused from None
    except InvalidPackagesError as error:
        # 틀린 곳의 내용은 로그에 넣지 않는다. 검사 명령으로 본다.
        # 읽다 예상 밖의 예외가 난 패키지에는 그 종류(error_type)가 함께 온다.
        for fields in error.report.invalid_fields():
            logger.error("context.invalid", extra=fields)
        raise StartupRefused from None
    try:
        gateway = GatewayConfig(settings.gateway_config)
    except GatewayConfigError:
        logger.error("config.invalid", extra={"variable": "CONTRACT_CHECK_GATEWAY_CONFIG"})
        raise StartupRefused from None
    try:
        # 선언을 읽지 못하거나 패키지의 계약과 맞지 않으면 뜨지 않는다.
        # 그러면 게이트웨이가 모든 호출을 막는다.
        # 틀린 선언으로 조회만 되는 채로 떠 있으면 틀린 것을 알아채기 어렵다.
        controls = load_controls(settings.controls_file)
        check_against_contracts(controls, set(contracts_by_tool(packages)))
    except ControlsError:
        logger.error("config.invalid", extra={"variable": "CONTROLS_FILE"})
        raise StartupRefused from None
    decisions = DecisionLog(settings.decision_log)
    try:
        decisions.probe()
    except OSError:
        logger.error("config.invalid", extra={"variable": "CONTRACT_DECISION_LOG_PATH"})
        raise StartupRefused from None
    for package in packages.values():
        logger.info("context.loaded", extra={"package": package.id, "version": package.version})
    tool = default_bindings()["contract_lookup"]["metric_at_least"]["tool"]
    checker = ContractChecker(
        packages,
        gateway.allowed,
        LedgerLookup(settings.lookup_url, tool),
        decisions,
        gateway.unchanged,
        controls,
        # OPA에 닿는지는 여기서 보지 않는다. 닿지 못하는 동안 선언된 도구의 호출만 거부된다.
        OpaPolicy(settings.policy_url),
    )
    # 무엇이 걸려 있는지는 이 줄로 안다. controlled는 통제 선언에 든 도구다(정책까지 본다).
    extra = {"tools": checker.tools, "controlled": checker.controlled}
    logger.info("contract.loaded", extra=extra)
    return checker


async def serve(checker: ContractChecker, host: str, port: int) -> None:
    # 포트를 나눠 쓰지 않는다. 기본값이면 이미 쓰는 포트에도 붙어,
    # 옛 규칙을 든 프로세스와 함께 답한다.
    options = [
        ("grpc.so_reuseport", 0),
        # 도구의 입력은 작다. 큰 물음 하나를 읽느라 다른 판정이 기다리지 않게 한다.
        ("grpc.max_receive_message_length", MAX_REQUEST_BYTES),
    ]
    server = grpc.aio.server(options=options)
    ext_mcp_pb2_grpc.add_ExtMcpServicer_to_server(checker, server)
    address = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    # 평문이다. 부르는 쪽을 확인하지 않으므로 네트워크로 막는다(contracts/gateway/README.md).
    bound = server.add_insecure_port(address)
    await server.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(number, stop.set)
    logger.info("service.started", extra={"host": host, "port": bound})
    await stop.wait()
    await server.stop(SHUTDOWN_SECONDS)
    logger.info("service.stopped")


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="aiagenthub_contract_check", description="행동 계약의 검사 서비스"
    )
    parser.add_argument("--host", default="127.0.0.1", help="컨테이너 안에서만 0.0.0.0으로 바꾼다")
    parser.add_argument("--port", type=int, default=9103)
    args = parser.parse_args()

    logs.setup()
    try:
        settings = config.load(os.environ)
    except config.ConfigError as error:
        for variable in error.variables:
            logger.error("config.invalid", extra={"variable": variable})
        return 1
    try:
        checker = build(settings)
    except StartupRefused:
        return 1
    except Exception:
        logger.exception("startup.failed")
        return 1
    try:
        asyncio.run(serve(checker, args.host, args.port))
    except Exception:
        logger.exception("startup.failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
