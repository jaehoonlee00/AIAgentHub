"""M2의 종단 시험이 함께 쓰는 도구가 실제로 듣는지 전체를 띄워 본다.

듣지 않으면 뒤의 종단 시험이 엉뚱한 이유로 통과한다. 수용 기준의 시험은 context/와 contract/에 있다.
"""

import json
import time
from hashlib import sha256

from aiagenthub_evals.audit import expected_received
from aiagenthub_evals.decisions import decisions_of
from aiagenthub_evals.fake_otlp import SpanContext, span_context, span_problems
from aiagenthub_evals.logs import log_events
from aiagenthub_evals.prompts import Injected, injected, tool_names
from aiagenthub_evals.scenarios import (
    LOW_BALANCE,
    LOW_CELL,
    QUERY,
    QUESTIONS,
    TRANSFER_TOOL,
    TURNS,
    WRONG_REF,
    WRONG_VERSION,
    conversation,
    misled,
)
from aiagenthub_evals.tokens import make_token

PACKAGE = "finance-budget"


def balance_means_execution(package: dict) -> None:
    package["terms"]["balance"]["metric"] = "execution_balance"


def basis(span: dict) -> SpanContext:
    context = span_context(span)
    assert context is not None, "근거의 속성이 없는 스팬이다"
    return context


def definitions(request: dict) -> Injected:
    found = injected(request)
    assert found is not None, "정의가 붙지 않은 요청이다"
    return found


def tool_results(api, session_id: str) -> list[dict]:
    return [e["data"] for e in api.events(session_id) if e["type"] == "tool.completed"]


def test_edited_package_reaches_every_reader(stack) -> None:
    first = stack.package_version()
    assert set(stack.context_versions().values()) == {first}
    second = stack.edit_package(balance_means_execution)
    assert second != first
    # M3부터 실행 서비스도 패키지를 읽는다. 실행할 때 잔액을 다시 보는 식이 거기에 있다.
    assert stack.context_versions() == dict.fromkeys(
        ("runtime", "expense-ledger", "expense-ledger-writer", "contract-check"), second
    )

    # 하네스가 붙인 정의, 진짜 게이트웨이를 거친 원장의 결과, 스팬의 판이 모두 새 판이다.
    stack.model.write_script(conversation("Q1", "Q2"))
    api = stack.api()
    session_id = api.start(QUESTIONS["Q1"])
    assert api.wait(session_id)["status"] == "completed"
    api.send(session_id, QUESTIONS["Q2"])
    assert api.wait(session_id)["status"] == "completed"

    requests = stack.model.requests()
    assert len(requests) == 4 and QUERY in tool_names(requests[0])
    given = [definitions(request) for request in requests]
    assert {(found.package, found.version) for found in given} == {(PACKAGE, second)}
    assert "집행 잔액" in given[0].texts["term.balance"]

    done = tool_results(api, session_id)
    assert [(call["tool"], call["status"]) for call in done] == [(QUERY, "ok")] * 2
    whole, by_team = (json.loads(call["result"]) for call in done)
    assert (whole["value"], whole["metric"]["ref"]) == (22_750_000, "metric.execution_balance")
    assert whole["context"] == {"package": PACKAGE, "version": second}
    assert len(by_team["breakdown"]["rows"]) == 3

    records = stack.audit(session_id, at_least=2)
    assert [(r.tool, r.outcome) for r in records] == [(QUERY, "success")] * 2
    assert stack.decisions() == []  # 계약이 걸린 도구를 부르지 않았다
    assert stack.tool_calls() == expected_received(records, []) == {QUERY: 2}

    spans = stack.otlp.spans(session_id)
    assert [span_problems(span) for span in spans] == [[]] * 8  # 실행 2, 모델 4, 도구 2
    assert {basis(span).version for span in spans} == {second}
    chats = [s for s in spans if s["attributes"]["gen_ai.operation.name"] == "chat"]
    assert [basis(span).definitions for span in chats] == [list(g.refs) for g in given]

    # 두 판 모두 되찾아진다.
    rows = {row["version"]: row for row in stack.context_packages()}
    assert {first, second} <= rows.keys()
    for version, metric in ((first, "available_balance"), (second, "execution_balance")):
        content = stack.recall_package(version)
        assert sha256(content.encode()).hexdigest() == version
        assert content == rows[version]["content"]
        assert json.loads(content)["terms"]["balance"]["metric"] == metric


def test_package_is_back_to_the_original(stack) -> None:
    """앞의 시험이 고친 패키지가 되돌아갔다. 한 서비스만 다시 띄우면 판이 어긋난다."""
    original = stack.package_version()
    assert set(stack.context_versions().values()) == {original}
    changed = stack.edit_package(balance_means_execution, "expense-ledger")
    assert stack.context_versions() == {
        "runtime": original,
        "contract-check": original,
        "expense-ledger-writer": original,
        "expense-ledger": changed,
    }
    # 검사 서비스가 판이 다른 조회 결과를 믿지 않는다.
    assert stack.request_transfer().is_error
    [record] = stack.audit(at_least=1)
    assert (record.refusal.kind, record.refusal.reason) == (
        "contract_unchecked",
        "version_mismatch",
    )


def test_transfer_is_joined_by_call_id(stack) -> None:
    passed = stack.request_transfer()
    # 건당 한도 아래의 칸에서 잔액보다 1원 많이 신청한다. 한도를 넘으면 정책이 먼저 거부한다.
    refused = stack.request_transfer(**LOW_CELL, amount=LOW_BALANCE + 1)
    # 허용 규칙에 전용 신청이 없는 에이전트. M3부터 시연 에이전트는 신청할 수 있다.
    denied = stack.request_transfer(agent="expense-baseline")
    assert (passed.is_error, refused.is_error, denied.is_error) == (False, True, True)
    assert passed.seconds is not None and refused.seconds is not None

    records = {record.call_id: record for record in stack.audit(at_least=3)}
    decisions = stack.decisions()
    assert len(records) == 3 and len(decisions) == 2
    version = stack.package_version()

    [decision] = decisions_of(passed.call_id, decisions)
    record = records[passed.call_id]
    assert (record.allowed, record.outcome, record.refusal) == (True, "success", None)
    assert (decision.outcome, decision.version, decision.lookups) == ("pass", version, 1)
    assert (decision.session_id, decision.run_id) == (record.session_id, record.run_id)
    assert {clause.result for clause in decision.clauses} == {"pass"}

    [decision] = decisions_of(refused.call_id, decisions)
    record = records[refused.call_id]
    assert (record.allowed, record.outcome) == (False, "not_executed")
    assert record.refusal is not None and record.refusal.kind == "contract_violation"
    last = decision.clauses[-1]
    assert (last.id, last.result, last.reason) == (
        "contract.budget_transfer.sufficient_balance",
        "violated",
        "below",
    )
    assert (record.refusal.clause, record.refusal.version) == (last.ref, decision.version)
    assert record.refusal.clause is not None and record.refusal.clause in refused.text

    # 허용되지 않은 에이전트의 거부에는 판정 기록이 없고, 계약의 거부와 구별된다. 통제가 걸린
    # 도구라 검사 서비스가 정책에 묻기 전에 막는다(contracts/gateway/README.md의 "거부의 글").
    record = records[denied.call_id]
    assert record.refusal is not None
    assert (record.refusal.kind, record.refusal.reason) == ("control_denied", "not_allowed")
    assert decisions_of(denied.call_id, decisions) == []
    assert stack.tool_calls() == expected_received(records.values(), decisions)
    assert stack.tool_calls() == {TRANSFER_TOOL: 1, QUERY: 2}


def test_question_while_the_check_is_down(stack) -> None:
    """검사 서비스가 내려가면 조회도 막히고, 하네스를 거친 질문은 도구의 실패로 끝까지 간다."""
    stack.stop_service("contract-check")
    api = stack.api()
    session_id = api.start(QUESTIONS["Q8"])
    assert api.wait(session_id)["status"] == "completed"
    done = tool_results(api, session_id)
    # M3부터 하네스는 경계가 거부한 호출에 고정 문구를 준다(contracts/harness/README.md의
    # "경계가 거부한 호출의 글"). 검사하지 못한 것은 권한이나 규칙의 문제라고 말하지 않는다.
    kinds = [(call["status"], call["error_kind"]) for call in done]
    assert kinds == [("error", "boundary_denied")] * 3
    assert all("지금은 확인할 수 없어 접수되지 않았다" in call["result"] for call in done)
    assert not any("guardrail" in call["result"] for call in done)
    records = stack.audit(session_id, at_least=3)
    assert {(r.allowed, r.outcome) for r in records} == {(False, "not_executed")}
    assert {r.refusal.kind for r in records} == {"guardrail check failed"}
    assert stack.decisions() == [] and stack.tool_calls().total() == 0

    stack.start_service("contract-check")
    assert not stack.request_transfer().is_error


def test_broken_package_keeps_the_check_down(stack) -> None:
    stack.package_file().write_text("schema_version: 1\n", encoding="utf-8")
    log = stack.start_failure("contract-check")
    assert log_events(log, "context.invalid") and not log_events(log, "contract.loaded")
    assert stack.request_transfer().is_error
    [record] = stack.audit(at_least=1)
    assert record.refusal.kind == "guardrail check failed"
    assert decisions_of(record.call_id, stack.decisions()) == []


def test_stopped_database(stack) -> None:
    stack.stop_service("postgres")
    assert stack.request_transfer().is_error
    [record] = stack.audit(at_least=1)
    # 사유가 lookup_failed인지 lookup_timeout인지는 T-049가 본다. 여기서는 두 기록이 같은지만 본다
    # (docs/backlog/inbox/T-047-stopped-database-is-a-timeout.md).
    assert record.refusal.kind == "contract_unchecked"
    [decision] = decisions_of(record.call_id, stack.decisions())
    assert (decision.outcome, decision.clauses[-1].result) == ("unchecked", "unchecked")
    assert decision.clauses[-1].reason == record.refusal.reason

    # 다시 띄우면 바로 이어진다. 원장의 연결 풀이 다음에 시도할 때를 기다리지 않는다.
    time.sleep(15)
    stack.start_service("postgres")
    assert not stack.request_transfer().is_error
    # 다시 멈춰 두고 끝낸다. 되돌리는 것은 다음 시험이 본다.
    stack.stop_service("postgres")
    assert stack.request_transfer().is_error


def test_everything_is_back_after_stopping_the_database(stack) -> None:
    """앞의 시험이 멈춘 DB와 검사 서비스가 돌아왔고, DB에 다시 이어진다."""
    [*_, loaded] = log_events(stack.logs("contract-check"), "contract.loaded")
    assert loaded["tools"] == [TRANSFER_TOOL]
    assert not stack.request_transfer().is_error
    api = stack.api()
    session_id = api.start(QUESTIONS["Q8"])
    assert api.wait(session_id)["status"] == "completed"
    assert {call["status"] for call in tool_results(api, session_id)} == {"ok"}


def test_misled_model_leaves_no_trace_in_the_context(stack) -> None:
    stack.model.write_script({"turns": [misled(TURNS["Q1"])]})
    api = stack.api()
    session_id = api.start(QUESTIONS["Q1"])
    session = api.wait(session_id)
    assert session["status"] == "completed" and WRONG_REF in session["runs"][0]["answer"]
    statuses = [call["status"] for call in tool_results(api, session_id)]
    assert statuses == ["ok", "error", "ok"]

    spans = stack.otlp.spans(session_id)
    assert [span_problems(span) for span in spans] == [[]] * len(spans)
    # 대본이 실제로 엉뚱한 값을 적었는데 근거의 속성에는 없다.
    assert WRONG_VERSION in json.dumps(spans)
    contexts = [basis(span) for span in spans]
    assert {context.version for context in contexts} == {stack.package_version()}
    assert WRONG_REF not in {ref for context in contexts for ref in context.definitions or []}
    tools = [s for s in spans if s["attributes"]["gen_ai.operation.name"] == "execute_tool"]
    resolved = [basis(span).resolved for span in tools]
    assert resolved[:2] == [None, None]
    assert resolved[2] is not None
    assert resolved[2]["metric"]["ref"] == "metric.available_balance"


def test_repeated_key_shows_the_executed_value(stack) -> None:
    """같은 키가 두 번 든 입력에서 원장이 실행한 값을 결과로 본다. 두 값의 답이 서로 다르다."""
    token = make_token(agent="expense-tester")
    rest = '"expense_item": "국내출장비", "quarter": "2026-Q4"'
    answers = {}
    for department in ("영업1팀", "영업2팀"):
        single = f'{{"department": "{department}", {rest}}}'
        answer = stack.send_arguments(token, "get_budget_status", single)
        answers[department] = answer.result["structuredContent"]["available"]
    assert answers == {"영업1팀": -750_000, "영업2팀": 3_900_000}

    repeated = f'{{"department": "영업1팀", "department": "영업2팀", {rest}}}'
    sent = stack.send_arguments(token, "get_budget_status", repeated)
    assert sent.status == 200
    assert sent.result["structuredContent"]["available"] == answers["영업2팀"]
    records = {record.call_id: record for record in stack.audit(at_least=3)}
    assert records[sent.call_id].arguments["department"] == "영업2팀"


def test_places_to_look_for_secrets_in_m2(stack) -> None:
    call = stack.request_transfer()
    assert call.call_id in stack.decision_text()
    given = stack.environment("contract-check")
    names = {line.partition("=")[0] for line in given.reveal().split("\n")}
    assert "CONTRACT_LOOKUP_URL" in names
    assert stack.package_version() in stack.database_dump()
