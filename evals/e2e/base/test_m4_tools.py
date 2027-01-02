"""M4의 브라우저 시험(T-143, T-144, T-145)이 함께 쓰는 도구가 실제로 듣는지 전체를 띄워 본다.

수용 기준의 시험은 console_chat/, console_transfer/, console_guard/에 있다. 여기서는 도우미가 뜻한
대로 도는지만 본다. 첫 시험은 T-142의 완료 기준이다.
"""

import json
import time

import pytest
from aiagenthub_evals.browser import Window
from aiagenthub_evals.keycloak import read_claims
from aiagenthub_evals.logs import find_secrets
from aiagenthub_evals.scenarios import REQUESTER
from aiagenthub_evals.scenarios_m3 import (
    APPROVER,
    BUDGET_TOOL,
    INITIAL,
    OTHER_OWNER,
    QUESTIONS,
    T1,
    TURNS,
    conversation,
)
from aiagenthub_evals.secret import bearer, lines_of

pytestmark = pytest.mark.stage2_only

QUESTION, ANSWER = QUESTIONS["조회"], TURNS["조회"]["answer"]


def ask(window: Window, question: str = QUESTION) -> str:
    """첫 화면에서 새 대화를 시작하고 대화의 번호를 준다."""
    page = window.page
    page.get_by_label("새 대화").fill(question)
    page.get_by_role("button", name="보내기").click()
    page.wait_for_url("**/sessions/*")
    return window.address.rpartition("/")[2]


def wait_for_state(window: Window, state: str) -> None:
    window.page.get_by_role("heading", level=1).filter(has_text=state).wait_for()


def test_a_question_is_asked_and_answered_on_the_screen(stack, people) -> None:
    """fin-kim이 로그인해 조회 질문을 보내면 도구 호출과 답이 보인다.

    보이는 것을 저장소, 콘솔이 넘긴 요청, MCP 서버가 받은 호출과 견준다.
    """
    stack.tap_console()
    stack.model.write_script(conversation("조회"))
    window = people.open(REQUESTER)
    session_id = ask(window)
    wait_for_state(window, "완료")

    page = window.page
    assert page.locator(".answer").inner_text().endswith(ANSWER)
    tool = page.locator(".call")
    assert BUDGET_TOOL in tool.locator("summary").inner_text()
    tool.locator("summary").click()
    assert f"{INITIAL['영업3팀'].available}" == "-500000"
    assert "-500000" in tool.inner_text().replace(",", "")

    # 저장소에는 이 사람의 대화 하나와 실행 하나가 있다.
    [session] = stack.sessions()
    assert (session["session_id"], session["created_by"]) == (session_id, REQUESTER)
    [run] = stack.runs(session_id)
    assert (run["message"], run["subject"], run["status"]) == (QUESTION, REQUESTER, "completed")
    assert stack.tool_calls() == {BUDGET_TOOL: 1}
    assert stack.api(REQUESTER).sessions()["own"][0]["session_id"] == session_id

    # 화면이 보낸 것과 콘솔이 넘긴 것. 콘솔은 로그인한 사람의 토큰만 싣는다.
    [made] = window.sent_to("POST", "/api/v1/sessions")
    assert made.status == 202
    [passed] = [r for r in stack.received("api") if r.method == "POST"]
    assert (passed.path, passed.user, passed.status) == ("/v1/sessions", REQUESTER, 202)
    assert "cookie" not in passed.headers and "x-user-id" not in passed.headers
    # 로그인하기 전의 401처럼 오류인 답도 브라우저의 콘솔에 남는다. 그 밖의 오류는 없다.
    assert [m for m in window.messages if "Failed to load resource" not in m] == []


def test_people_do_not_share_a_login(stack, people) -> None:
    first, second = people.open(REQUESTER), people.open(OTHER_OWNER)
    for window, user in ((first, REQUESTER), (second, OTHER_OWNER)):
        window.page.reload()
        assert window.person() == user
        assert window.call("GET", "/me").body["user"] == user
    assert first.cookies()["console_session"] != second.cookies()["console_session"]
    # 같은 창의 새 탭은 로그인을 나눠 쓴다.
    assert first.person(first.tab()) == REQUESTER
    assert people.open().cookies() == {}


def test_a_title_with_a_direction_mark_stays_inside_its_place(stack, people) -> None:
    """남이 쓴 대화의 이름이 운영자의 목록에서 옆의 글을 뒤집지 못한다(PR 150의 남은 제안)."""
    stack.model.script(error_status=401)
    api = stack.api(REQUESTER)
    api.wait(api.start("\u202e목록을 뒤집는 이름"))
    window = people.open(stack.operator)
    [row] = window.page.locator("ul.sessions li").all()
    title = row.locator("bdi").filter(has_text="목록을 뒤집는 이름")
    assert title.inner_text() == "\\u202e목록을 뒤집는 이름"
    assert title.get_attribute("dir") == "ltr"
    assert "\u202e" not in window.text()


def test_an_answer_can_be_held_back(stack, people) -> None:
    """도구 호출이 끝나고 답이 오기 전의 화면을 볼 수 있다(AC-M4-04)."""
    script = conversation("조회")
    script["turns"][0] |= {"answer_after": 6}
    stack.model.write_script(script)
    window = people.open(REQUESTER)
    ask(window)
    window.page.locator(".call summary").filter(has_text=BUDGET_TOOL).wait_for()
    assert "답하는 중" in window.page.get_by_role("heading", level=1).inner_text()
    assert ANSWER not in window.text()
    wait_for_state(window, "완료")
    assert ANSWER in window.text()


def test_short_tokens_are_renewed_and_an_ended_login_is_not(stack, people) -> None:
    """수명이 지나면 콘솔이 새 토큰으로 넘기고, Keycloak에서 끊으면 넘기지 못한다(AC-M4-03)."""
    stack.tap_console()
    stack.keycloak.shorten_tokens(10)
    window = people.open(REQUESTER)
    assert window.call("GET", "/api/v1/sessions").status == 200
    first = stack.received("api")[-1].authorization
    time.sleep(11)
    assert window.call("GET", "/api/v1/sessions").status == 200
    last = stack.received("api")[-1].authorization
    assert None not in (first, last) and first != last

    stack.keycloak.end_logins(REQUESTER)
    before = len(stack.received("api"))
    assert window.call("GET", "/api/v1/sessions").status == 401
    assert len(stack.received("api")) == before

    # 콘솔이 주고받은 비밀을 모아 남은 기록에서 찾을 수 있다.
    kinds = {name for received in stack.received("keycloak") for name in received.secrets}
    assert {"code", "code_verifier", "refresh_token", "access_token"} <= kinds

    # 되돌리면 처음의 수명으로 나온다.
    stack.keycloak.restore()
    claims = read_claims(stack.keycloak.token(REQUESTER))
    assert 285 <= claims["exp"] - claims["iat"] <= 295


def test_other_origins_open_next_to_the_console(stack, people, elsewhere) -> None:
    """다른 호스트와 다른 포트의 페이지에서 콘솔로 보낸 요청과 그 결과를 볼 수 있다(AC-M4-12)."""
    stack.tap_console()
    window = people.open(APPROVER)
    path = elsewhere.put(
        "<title>elsewhere</title><script>"
        f"fetch('{stack.console_url}/api/v1/sessions', {{method: 'POST', credentials: 'include',"
        " mode: 'no-cors', body: '{\"message\": \"x\"}'})"
        ".catch(() => 0).then(() => { document.title = 'sent'; });</script>"
    )
    for origin in (elsewhere.other_host, elsewhere.other_port):
        page = window.context.new_page()
        page.goto(origin + path)
        page.wait_for_function("document.title === 'sent'")
    # no-cors의 답은 페이지도 도우미도 읽지 못한다. 콘솔이 넘기지 않은 것은 아래에서 본다.
    assert len(window.sent_to("POST", "/api/v1/sessions")) == 2
    hosts = [visit.host.partition(":")[0] for visit in elsewhere.visits if visit.path == path]
    assert hosts == ["127.0.0.1", "localhost"]
    # 쿠키는 포트를 가리지 않는다. 포트만 다른 서버는 콘솔의 쿠키를 받는다.
    cookies = [set(visit.cookies) for visit in elsewhere.visits if visit.path == path]
    assert "console_session" not in cookies[0] and "console_session" in cookies[1]
    assert [r for r in stack.received("api") if r.method == "POST"] == []
    assert stack.sessions() == []


@pytest.mark.parametrize(
    ("service", "step"),
    [("gateway", "tool_call"), ("contract-check", "judgement"), ("approvals", "decision")],
)
def test_records_can_be_hidden_from_the_trail(stack, service, step) -> None:
    """기록 하나를 읽지 못하게 하면 처리 기록의 그 단계만 찾지 못하고, 쓰기는 그대로 된다."""
    call = stack.request_transfer("expense-agent", **T1)
    request_id = call.content["request_id"]
    stack.trail(request_id)  # 감사 기록이 쓰일 때까지 기다린다
    stack.hide_records(service)
    assert stack.desk.approve(APPROVER, request_id).request["status"] == "executed"

    def missing() -> set[str]:
        body = stack.desk.trail(APPROVER, request_id).body
        return {name for name, found in body.items() if '"not_found"' in json.dumps(found)}

    assert missing() == {step}
    # 시험의 도우미는 그대로 읽는다.
    assert stack.trail(request_id).problems() == []
    stack.show_records(service)
    assert missing() == set()


def test_the_console_stops_and_comes_back(stack, people) -> None:
    """콘솔을 죽였다 띄우면 로그인이 풀리고, 다시 로그인하면 된다."""
    window = people.open(REQUESTER)
    stack.kill_service("console")
    with pytest.raises(RuntimeError, match="답하지 않았다"):
        window.call("GET", "/me")
    stack.start_service("console")
    assert window.call("GET", "/me").status == 401
    window.context.clear_cookies()
    window.log_in(REQUESTER)
    assert window.call("GET", "/me").status == 200


def test_secrets_of_a_login_are_collected(stack, people) -> None:
    """창을 지나간 비밀이 모이고, 로그에는 없다."""
    stack.tap_console()
    window = people.open(REQUESTER)
    secrets = window.secrets()
    assert {"쿠키 console_session", "code", "state", "확인값"} <= set(secrets)
    assert window.cookies()["console_session"] in secrets["쿠키 console_session"]
    codes = [r.secrets["code"] for r in stack.received("keycloak") if "code" in r.secrets]
    assert set(codes) == set(secrets["code"])
    [sent] = {r.authorization for r in stack.received("api")}
    given = [r.secrets for r in stack.received("keycloak") if "access_token" in r.secrets]
    assert sent in [bearer(secrets["access_token"]) for secrets in given]
    found = find_secrets(
        {name: lines_of(values) for name, values in secrets.items()},
        {"콘솔의 로그": stack.logs("console"), "진입 API의 로그": stack.logs("runtime")},
    )
    assert found == []
