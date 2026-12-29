"""시연용 보기 명령. 이벤트와 감사 기록의 모양은 계약의 것이다."""

import json

from evals.demo.show import audit_lines, event_lines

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
