"""보낸 것의 결과를 모를 때, 그 뒤에 시작한 조회를 읽기 전에는 다시 보내기가 열리지 않는다(T-137).

열리면 사람이 같은 질문이나 승인을 두 번 보낸다. 답이 오는 차례를 브라우저에서 붙잡아 만든다.
"""

import pytest
from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import APPROVER, QUESTIONS, T1, conversation
from playwright.sync_api import Route

pytestmark = pytest.mark.stage2_only

LOCKED = "대화를 다시 읽은 뒤에 보낼 수 있습니다."


def test_a_late_read_does_not_reopen_sending(stack, people) -> None:
    stack.model.write_script(conversation("조회", "결과"))
    api = stack.api(REQUESTER)
    session_id = api.start(QUESTIONS["조회"])
    api.wait(session_id)
    window = people.open(REQUESTER, f"/sessions/{session_id}")
    page, path = window.page, f"**/api/v1/sessions/{session_id}"
    page.get_by_role("heading", level=1).filter(has_text="완료").wait_for()

    # 첫 조회는 붙잡아 두고, 그 뒤의 조회는 reading을 켤 때까지 실패하게 한다.
    held: list[Route] = []
    reading = False

    def read(route: Route) -> None:
        if not held:
            held.append(route)
        elif reading:
            route.continue_()
        else:
            route.fulfill(status=404, json={"code": "session_not_found"})

    page.route(path, read)
    page.route(f"{path}/messages", lambda route: route.abort())
    again = page.get_by_role("button", name="대화 다시 읽기")
    with page.expect_request(path):
        again.click()
    page.get_by_label("이어서 질문하기").fill(QUESTIONS["결과"])
    send = page.get_by_role("button", name="보내기")
    send.click()
    page.get_by_text(LOCKED).wait_for()
    assert len(held) == 1 and send.is_disabled()

    # 붙잡아 둔 조회가 이제 온다.
    held[0].continue_()
    page.wait_for_timeout(500)
    assert send.is_disabled() and page.get_by_text(LOCKED).is_visible()

    # 보낸 뒤에 시작한 조회를 읽으면 열린다. 저장소에 새 실행은 없다.
    reading = True
    again.click()
    page.get_by_text(LOCKED).wait_for(state="detached")
    assert send.is_enabled()
    assert len(stack.runs(session_id)) == 1


def test_an_approval_whose_answer_is_lost_stays_closed_until_read(stack, people) -> None:
    """승인은 반영됐는데 답만 끊겼다. 실패로도 실행됨으로도 적지 않고, 읽어야 안다."""
    request_id = stack.request_transfer("expense-agent", **T1).content["request_id"]
    window = people.open(APPROVER, f"/approvals/{request_id}")
    page = window.page

    def lose_the_answer(route: Route) -> None:
        route.fetch()
        route.abort()

    page.route(f"**/desk/v1/transfer-requests/{request_id}/approve", lose_the_answer)
    approve = page.get_by_role("button", name="승인", exact=True)
    approve.click()
    now = page.locator("[aria-live]")
    now.get_by_text("결과를 모름").first.wait_for()
    assert approve.is_disabled() and "실행됨" not in now.inner_text()
    assert stack.executions(request_id) == 1

    page.get_by_role("button", name="지금의 상태 읽기").click()
    now.get_by_text("실행됨").first.wait_for()
    assert approve.count() == 0 and stack.executions() == 1
