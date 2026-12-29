"""하네스. 진입 API는 여기서 내보내는 이름만 쓴다(contracts/harness/README.md)."""

from contextlib import AbstractAsyncContextManager

from aiagenthub_harness.contract import Harness, HarnessError, HarnessEvent, RunRequest

__all__ = ["Harness", "HarnessError", "HarnessEvent", "RunRequest", "open_harness"]


def open_harness() -> AbstractAsyncContextManager[Harness]:
    # 계약의 자료형만 쓰는 쪽이 Deep Agents까지 불러오지 않게 여기서 불러온다.
    from aiagenthub_harness.runtime import open_runtime

    return open_runtime()
