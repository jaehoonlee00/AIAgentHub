"""AC-12: 중단된 세션의 트레이스에 중단 전과 재개 뒤가 모두 있고, 끝난 호출은 온전히 보인다."""

import json

from aiagenthub_evals.fake_otlp import span_problems


def test_ac12_trace_covers_both_runs(stack, interrupted) -> None:
    spans = stack.otlp.spans(interrupted.session_id)
    assert [span_problems(span) for span in spans] == [[]] * len(spans)
    assert stack.otlp.rejected() == []

    def of(run_id: str, operation: str) -> list[dict]:
        wanted = (run_id, operation)
        return [
            span
            for span in spans
            if (
                span["attributes"]["aiagenthub.run_id"],
                span["attributes"]["gen_ai.operation.name"],
            )
            == wanted
        ]

    before, after = interrupted.first_run, interrupted.resumed_run
    assert {span["attributes"]["aiagenthub.run_id"] for span in spans} == {before, after}
    assert {span["attributes"]["user.id"] for span in spans} == {"finance-01"}
    # 실행 하나가 트레이스 하나이고, 세션 기록이 가리키는 것과 같다.
    recorded = {run["run_id"]: run["trace_id"] for run in interrupted.session["runs"]}
    assert recorded[before] != recorded[after]
    for span in spans:
        assert span["trace_id"] == recorded[span["attributes"]["aiagenthub.run_id"]]

    # 끝난 모델 호출. 가짜 모델이 답한 횟수와 같고 입력, 출력, 걸린 시간이 있다.
    chats = {run_id: of(run_id, "chat") for run_id in (before, after)}
    requests = stack.model.requests()
    assert len(chats[before]) == interrupted.model_calls_before_kill == 2
    assert len(chats[after]) == len(requests) - interrupted.model_calls_before_kill == 2
    for span in chats[before] + chats[after]:
        assert json.loads(span["attributes"]["gen_ai.input.messages"])
        assert json.loads(span["attributes"]["gen_ai.output.messages"])
        assert span["end_ns"] > span["start_ns"]

    # 끝난 도구 호출. 이벤트에 끝났다고 남은 것마다 입력과 출력이 같은 스팬이 있다.
    # 끊긴 둘째 호출의 스팬은 없어도 되고, 있다면 온전하지 않아도 된다.
    for run_id, tools in (
        (before, ["get_budget_status"]),
        (after, ["list_expenses", "check_expense_policy"]),
    ):
        done = interrupted.of(run_id, "tool.completed")
        assert [item["tool"] for item in done] == tools
        started = {item["call_id"]: item for item in interrupted.of(run_id, "tool.started")}
        by_call = {s["attributes"]["aiagenthub.call_id"]: s for s in of(run_id, "execute_tool")}
        for item in done:
            span = by_call[item["call_id"]]
            attributes = span["attributes"]
            assert attributes["gen_ai.tool.name"] == item["tool"]
            assert (
                json.loads(attributes["gen_ai.tool.call.arguments"])
                == started[item["call_id"]]["arguments"]
            )
            assert attributes["gen_ai.tool.call.result"] == item["result"]
            assert span["end_ns"] > span["start_ns"]

    # 재개한 실행은 뿌리까지 온전하다.
    [root] = of(after, "invoke_agent")
    assert root["attributes"]["aiagenthub.resumed"] is True
    assert root["parent_span_id"] is None
