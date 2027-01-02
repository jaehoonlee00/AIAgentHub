"""브라우저 종단 시험의 공용 도구."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from playwright.sync_api import Browser, Error, sync_playwright

# 클라우드 세션에 미리 깔린 것. 거기서는 브라우저를 내려받는 곳(cdn.playwright.dev)이 막혀 있다.
PREINSTALLED = Path("/opt/pw-browsers/chromium")


def chromium() -> str | None:
    """띄울 Chromium. E2E_CHROMIUM, 미리 깔린 것, playwright가 받은 것(None)의 차례다."""
    if given := os.environ.get("E2E_CHROMIUM"):
        return given
    return str(PREINSTALLED) if PREINSTALLED.exists() else None


# 파일마다 닫는다. 열려 있는 동안에는 같은 프로세스에서 asyncio.run이 돌지 않는다.
@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        try:
            opened = playwright.chromium.launch(executable_path=chromium())
        except Error as error:
            pytest.fail(
                "Chromium을 띄우지 못했다. "
                "`uv run playwright install --only-shell chromium`으로 받거나 "
                f"E2E_CHROMIUM에 실행 파일을 준다.\n{error.message}"
            )
        yield opened
        opened.close()
