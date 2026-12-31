"""시연용 보기 명령. 이벤트와 감사 기록의 모양은 계약의 것이다."""

import json

from evals.demo.show import audit_lines, event_lines, looked_up, outcome

SESSION = "6f1c0a52-8d3e-4b7a-9c21-0e5d4f3a2b1c"
CALL = "5a1f0a0e-3c0a-4a53-8f0b-6f1f6f1f2a11"
RUN = "0b0c2f0e-6a52-4c55-9a55-0f8f5f2f7f10"


def event(seq: int, kind: str, data: dict) -> dict:
    at = "2026-12-29T02:26:38.383Z"
    return {"seq": seq, "run_id": RUN, "type": kind, "at": at, "data": data}


def test_events_become_one_line_each() -> None:
    call = {"call_id": CALL, "tool": "list_expenses"}
    stream = [
        event(1, "message.user", {"text": "질문", "user": "finance-01"}),
        event(2, "tool.started", {**call, "arguments": {"department": "영업1팀"}}),
        event(3, "tool.completed", {**call, "status": "ok", "result": "{}"}),
        event(4, "run.interrupted", {}),
        event(5, "run.failed", {"error_code": "model_auth_failed"}),
    ]
    shown = list(event_lines(stream))
    assert len(shown) == 5
    assert "02:26:38.383" in shown[0] and shown[0].endswith("질문")
    assert "영업1팀" in shown[1]
    assert shown[2].endswith("list_expenses ok")
    assert "run.interrupted" in shown[3]
    assert shown[4].endswith("model_auth_failed")
    # 강제 종료할 때는 그 도구가 시작되는 줄에서 멈춘다.
    assert list(event_lines(stream, "list_expenses")) == shown[:2]
    assert list(event_lines(stream, "check_expense_policy")) == shown


def test_audit_shows_only_the_session() -> None:
    def record(session_id: str, **more) -> str:
        line = {
            "level": "info",
            "time": "2026-12-29T02:26:38.383Z",
            "scope": "request",
            "trace.id": "a" * 32,
            "audit.method": "tools/call",
            "audit.user": "finance-01",
            "audit.agent": "expense-agent",
            "audit.session_id": session_id,
            "audit.run_id": RUN,
            "audit.call_id": CALL,
            "audit.tool": "get_budget_status",
            "audit.arguments": {"department": "영업1팀"},
        }
        return json.dumps(line | more, ensure_ascii=False) + "\n"

    text = (
        record(SESSION, **{"audit.is_error": False})
        + record(RUN, **{"audit.is_error": False})
        + record(SESSION, reason="Authorization", error="denied")
    )
    shown = "\n".join(audit_lines(text, SESSION))
    assert shown.count(CALL) == 2
    assert "finance-01 / expense-agent  get_budget_status  허용  success" in shown
    assert "거부(denied)  not_executed" in shown


def test_audit_tells_a_missing_call_id_from_a_repeated_one() -> None:
    def record(**more) -> str:
        line = {
            "level": "info",
            "time": "2026-12-29T02:26:38.383Z",
            "scope": "request",
            "trace.id": "a" * 32,
            "audit.method": "tools/call",
            "audit.user": "finance-01",
            "audit.agent": "expense-agent",
            "audit.session_id": SESSION,
            "audit.run_id": RUN,
            "audit.tool": "get_budget_status",
            "audit.arguments": {"department": "영업1팀"},
            "reason": "Authorization",
            "error": "denied",
        }
        return json.dumps(line | more) + "\n"

    missing, repeated = (
        "\n".join(audit_lines(text, SESSION))
        for text in (record(), record(**{"audit.call_id": [CALL, RUN]}))
    )
    assert "call_id 없음" in missing
    assert f'call_id ["{CALL}", "{RUN}"]' in repeated


def test_semantic_query_shows_the_metric_value_and_version() -> None:
    context = {"package": "finance-budget", "version": "0123456789ab" + "0" * 52}
    metric = {"ref": "metric.available_balance", "label": "가용 잔액", "unit": "krw"}

    def line(**result) -> str:
        return looked_up(json.dumps({"context": context} | result))

    rows = [{"key": "영업3팀", "value": -500_000}, {"key": "영업1팀", "value": None}]
    found = line(status="ok", metric=metric, value=19_150_000, breakdown={"rows": rows})
    assert found == "  가용 잔액, 19,150,000, 영업3팀 -500,000, 영업1팀 값 없음  판 0123456789ab"
    assert line(status="not_found", metric=metric) == "  가용 잔액, not_found  판 0123456789ab"
    unknown = line(status="undefined", undefined=[{"kind": "metric", "name": "불용액"}])
    assert unknown == "  정의되지 않음: 불용액  판 0123456789ab"
    # 다른 도구의 결과, 글, 실패해서 결과가 없는 것
    for other in (json.dumps({"found": True, "context": context}), "[]", "거부됨", None):
        assert looked_up(other) == ""


def test_transfer_results_show_the_number_state_and_reason() -> None:
    given = {
        "request_id": "TRQ-7K2M9QXA",
        "from_department": "영업2팀",
        "to_department": "영업1팀",
        "expense_item": "국내출장비",
        "quarter": "2026-Q4",
        "amount": 750_000,
    }

    def line(tool: str, result: dict | str, status: str = "ok") -> str:
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        return outcome({"tool": tool, "status": status, "result": text})

    accepted = line("request_budget_transfer", given | {"status": "pending", "message": "접수"})
    assert accepted == "  TRQ-7K2M9QXA pending 영업2팀 -> 영업1팀 750,000원"
    # 사유는 사람이 쓴 글이다. 화면을 바꾸는 글자는 풀어 적는다.
    rejected = given | {"status": "rejected", "applied": False, "rejection_reason": "행사\u202e"}
    found = line("get_transfer_requests", {"requests": [rejected]})
    assert found.endswith("750,000원 원장에 반영: False 사유: 행사\\u202e")
    assert line("get_transfer_requests", {"requests": []}) == "  신청 없음"
    denied = line("request_budget_transfer", "권한이 없다. 접수되지 않았다.", "error")
    assert denied == "  권한이 없다. 접수되지 않았다."


def test_budget_status_shows_the_four_amounts() -> None:
    amounts = {"allocated": 4_000_000, "spent": 3_600_000, "committed": 900_000}
    content = {"found": True, "available": -500_000, "overspent": 0} | amounts
    data = {"tool": "get_budget_status", "status": "ok", "result": json.dumps(content)}
    assert outcome(data) == "  편성 4,000,000, 집행 3,600,000, 약정 900,000, 가용 잔액 -500,000"
    assert outcome(data | {"result": json.dumps({"found": False, "message": "없다"})}) == ""
