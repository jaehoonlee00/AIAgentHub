"""하네스. 진입 API는 여기서 내보내는 이름만 쓴다(contracts/harness/README.md)."""

from contextlib import AbstractAsyncContextManager

from aiagenthub_harness.contract import Harness, HarnessError, HarnessEvent, RunRequest

__all__ = ["Harness", "HarnessError", "HarnessEvent", "RunRequest", "open_harness"]


def open_harness() -> AbstractAsyncContextManager[Harness]:
    raise NotImplementedError("하네스는 T-013이 구현한다")
