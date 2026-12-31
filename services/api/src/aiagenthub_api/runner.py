"""실행을 백그라운드에서 돌리고 이벤트를 저장한다.

약속은 contracts/harness/README.md의 "진입 API가 지킬 것"이다.
"""

import asyncio
import logging
from contextlib import suppress
from uuid import UUID

from aiagenthub_harness import Harness, HarnessError, RunRequest

from aiagenthub_api.identity import Caller
from aiagenthub_api.store import Run, Store
from aiagenthub_api.tokens import TokenSigner

logger = logging.getLogger("aiagenthub_api.runner")

# DB가 응답하지 않아도 종료가 끝없이 기다리지 않게 한다.
FINISH_SECONDS = 10

ERROR_CODES = {
    "model_auth_failed",
    "model_unavailable",
    "model_error",
    "step_limit",
    "agent_definition_invalid",
    "internal_error",
}


class _Live:
    """도는 실행 하나."""

    task: asyncio.Task[None]

    def __init__(self) -> None:
        self.changed = asyncio.Event()

    def notify(self) -> None:
        self.changed.set()
        self.changed = asyncio.Event()


class Runner:
    def __init__(self, harness: Harness, store: Store, signer: TokenSigner) -> None:
        self._harness = harness
        self._store = store
        self._signer = signer
        self._live: dict[UUID, _Live] = {}

    def start(self, run: Run, caller: Caller) -> None:
        """caller는 이 실행을 시작한 요청의 사람이다. 역할은 실행이 도는 동안 메모리에만 있다."""
        live = self._live[run.session_id] = _Live()
        live.task = asyncio.create_task(self._execute(run, caller, live))

    def changed(self, session_id: UUID) -> asyncio.Event | None:
        """새 이벤트가 저장되거나 실행이 끝나면 켜지는 신호. 도는 실행이 없으면 None이다.

        신호를 먼저 얻고 저장된 이벤트를 읽어야 그 사이에 저장된 것을 놓치지 않는다.
        """
        live = self._live.get(session_id)
        return None if live is None else live.changed

    async def stop(self) -> None:
        """도는 실행을 모두 취소하고 중단으로 기록될 때까지 기다린다."""
        tasks = [live.task for live in self._live.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute(self, run: Run, caller: Caller, live: _Live) -> None:
        ids = {"session_id": str(run.session_id), "run_id": str(run.run_id)}
        try:
            status, error_code = await self._consume(run, caller, live, ids)
            # 끝을 기록하는 도중에 취소돼도 기록은 마친다.
            finishing = asyncio.create_task(
                asyncio.wait_for(self._store.finish(run, status, error_code), FINISH_SECONDS)
            )
            with suppress(asyncio.CancelledError):
                await asyncio.shield(finishing)
            await finishing
            logger.info("run.finished", extra={**ids, "status": status, "error_code": error_code})
        except Exception:
            # DB에 쓰지 못했다. 실행은 running으로 남고 다시 띄울 때 정리된다.
            logger.exception("run.not_recorded", extra=ids)
        finally:
            # 끝났다고 저장한 직후에 다음 실행이 이미 시작됐을 수 있다. 그 자리는 지우지 않는다.
            if self._live.get(run.session_id) is live:
                del self._live[run.session_id]
            live.notify()

    async def _consume(
        self, run: Run, caller: Caller, live: _Live, ids: dict[str, str]
    ) -> tuple[str, str | None]:
        def tool_token() -> str:
            # 인자를 받지 않는다. 하네스가 신원을 바꿔 서명받을 수 없다.
            return self._signer.sign(
                subject=run.subject,
                agent_id=run.agent_id,
                session_id=str(run.session_id),
                run_id=str(run.run_id),
                # 부를 때마다 정한다. 로그인 토큰의 exp가 지나면 빈 목록이 된다.
                grants=caller.grants_for(run.subject),
            )

        request = RunRequest(
            session_id=str(run.session_id),
            run_id=str(run.run_id),
            message_id=str(run.message_id),
            message=run.message,
            agent_id=run.agent_id,
            subject=run.subject,
            tool_token=tool_token,
        )
        try:
            events = self._harness.run(request)
            try:
                async for event in events:
                    await self._store.append(run, event.type, event.data)
                    live.notify()
            finally:
                # 저장에 실패해 반복을 그만둘 때 하네스가 뒤에서 계속 돌지 않게 한다.
                if (close := getattr(events, "aclose", None)) is not None:
                    await close()
        except asyncio.CancelledError:
            return "interrupted", None
        except HarnessError as error:
            code = error.code if error.code in ERROR_CODES else "internal_error"
            return "failed", code
        except Exception:
            logger.exception("run.crashed", extra=ids)
            return "failed", "internal_error"
        return "completed", None
