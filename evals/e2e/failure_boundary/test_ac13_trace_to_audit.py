"""AC-13: 트레이스의 도구 호출에서 공통 식별자로 감사 기록 한 건을 찾는다."""

import json


def test_ac13_every_tool_span_leads_to_one_audit_record(stack, interrupted) -> None:
    spans = [
        span
        for span in stack.otlp.spans(interrupted.session_id)
        if span["attributes"]["gen_ai.operation.name"] == "execute_tool"
        and "gen_ai.tool.call.result" in span["attributes"]
    ]
    assert len(spans) == 3  # 죽기 전 하나, 재개 뒤 둘
    assert {span["attributes"]["aiagenthub.run_id"] for span in spans} == {
        interrupted.first_run,
        interrupted.resumed_run,
    }
    # 세션으로 좁히지 않고 이 시험의 감사 기록 전체에서 찾는다.
    stack.audit(interrupted.session_id, at_least=4)
    records = stack.audit()
    for span in spans:
        attributes = span["attributes"]
        [record] = [r for r in records if r.call_id == attributes["aiagenthub.call_id"]]
        assert record.trace_id == span["trace_id"]
        assert record.session_id == attributes["session.id"]
        assert record.run_id == attributes["aiagenthub.run_id"]
        assert (record.user, record.agent) == (
            attributes["user.id"],
            attributes["gen_ai.agent.name"],
        )
        assert record.tool == attributes["gen_ai.tool.name"]
        assert record.arguments == json.loads(attributes["gen_ai.tool.call.arguments"])
        assert (record.allowed, record.outcome) == (True, "success")
