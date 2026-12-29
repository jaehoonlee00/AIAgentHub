"""AC-M2-11: 트레이스에 모델에게 준 정의와 도구가 쓴 정의, 패키지의 판이 남는다."""

import json
import re

from aiagenthub_evals.fake_otlp import SpanContext, span_context, span_problems
from aiagenthub_evals.prompts import Injected, injected
from aiagenthub_evals.scenarios import QUERY, TURNS, WRONG_REF, WRONG_VERSION, misled


def given(request: dict) -> Injected:
    found = injected(request)
    assert found is not None, "정의가 붙지 않은 요청이다"
    return found


def basis(span: dict) -> SpanContext:
    context = span_context(span)
    assert context is not None, "근거의 속성이 없는 스팬이다"
    return context


def of(spans: list[dict], operation: str) -> list[dict]:
    found = [s for s in spans if s["attributes"]["gen_ai.operation.name"] == operation]
    return sorted(found, key=lambda span: span["start_ns"])


def test_ac_m2_11_trace_names_the_definitions(stack, ask) -> None:
    asked = ask("Q1")
    spans = stack.otlp.spans(asked.session_id)  # 세션 ID로 찾는다
    version = stack.package_version()
    assert [span_problems(span) for span in spans] == [[]] * len(spans)
    assert stack.otlp.rejected() == []
    assert {span["attributes"]["session.id"] for span in spans} == {asked.session_id}
    [root], chats, [tool] = (of(spans, name) for name in ("invoke_agent", "chat", "execute_tool"))
    assert len(chats) == len(asked.requests) == 2

    # 세 종류의 스팬 모두에 패키지와 판이 있다.
    for span in spans:
        context = basis(span)
        assert (context.package, context.version) == ("finance-budget", version)

    # 모델 호출: 그 요청에 넣어 준 정의의 id 목록
    for span, request in zip(chats, asked.requests, strict=True):
        told = given(request)
        assert told.refs
        assert basis(span).definitions == list(told.refs)
        assert basis(span).resolved is None
        # M1의 내용: 입력, 출력, 걸린 시간. 입력에는 붙인 정의가 그대로 있다.
        sent = span["attributes"]["gen_ai.input.messages"]
        assert json.loads(sent) and json.loads(span["attributes"]["gen_ai.output.messages"])
        assert all(ref in sent for ref in told.refs)
        assert span["end_ns"] > span["start_ns"]

    # 도구 호출: 풀린 지표와 범위, 쓰인 정의의 id. 도구 결과의 것과 같다.
    [result] = asked.results
    context = basis(tool)
    assert context.definitions == result["definitions"]
    assert context.resolved == {"metric": result["metric"], "scope": result["scope"]}
    assert result["metric"]["ref"] == "metric.available_balance"
    assert result["scope"]["departments"] == ["영업1팀", "영업2팀", "영업3팀"]
    assert result["scope"]["expense_items"] == ["국내출장비", "해외출장비"]
    assert result["scope"]["quarters"] == ["2026-Q3", "2026-Q4"]

    # M1의 내용: 입력, 출력, 걸린 시간, 감사 기록과 잇는 식별자
    attributes = tool["attributes"]
    [started] = [e["data"] for e in asked.events if e["type"] == "tool.started"]
    [done] = [e["data"] for e in asked.events if e["type"] == "tool.completed"]
    assert attributes["gen_ai.tool.name"] == QUERY
    assert json.loads(attributes["gen_ai.tool.call.arguments"]) == started["arguments"]
    assert attributes["gen_ai.tool.call.result"] == done["result"]
    assert tool["end_ns"] > tool["start_ns"]
    [record] = stack.audit(asked.session_id, at_least=1)
    assert record.call_id == attributes["aiagenthub.call_id"] == done["call_id"]
    assert record.trace_id == tool["trace_id"] == root["trace_id"]
    assert (record.session_id, record.run_id) == (
        attributes["session.id"],
        attributes["aiagenthub.run_id"],
    )
    assert (record.tool, record.allowed, record.outcome) == (QUERY, True, "success")
    assert root["parent_span_id"] is None


def test_ac_m2_11_values_do_not_come_from_the_model(stack, ask) -> None:
    """모델이 도구 입력과 답에 엉뚱한 id와 판을 적어도 스팬의 근거에는 들어가지 않는다."""
    asked = ask("Q1", script={"turns": [misled(TURNS["Q1"])]})
    spans = stack.otlp.spans(asked.session_id)
    assert [span_problems(span) for span in spans] == [[]] * len(spans)
    # 대본이 엉뚱한 값을 실제로 적었고, 스팬의 입력과 출력에는 그대로 남았다.
    done = [e["data"] for e in asked.events if e["type"] == "tool.completed"]
    assert [call["status"] for call in done] == ["ok", "error", "ok"]
    assert WRONG_REF in json.dumps(spans) and WRONG_VERSION in json.dumps(spans)

    version = stack.package_version()
    assert version != WRONG_VERSION
    for span in spans:
        attributes = span["attributes"]
        named = {k: v for k, v in attributes.items() if ".context" in k}
        assert named and WRONG_VERSION[:12] not in json.dumps(named)
        assert basis(span).version == version

    chats, tools = of(spans, "chat"), of(spans, "execute_tool")
    assert len(chats) == len(asked.requests) == 4
    for span, request in zip(chats, asked.requests, strict=True):
        assert basis(span).definitions == list(given(request).refs)
    # 지표 자리에 id를 적은 호출(undefined)과 거부된 호출에는 정의도 풀린 것도 없다.
    undefined, refused, real = (basis(span) for span in tools)
    assert (undefined.definitions, undefined.resolved) == (None, None)
    assert (refused.definitions, refused.resolved) == (None, None)
    [told, result] = asked.results
    assert told["status"] == "undefined"
    assert real.definitions == result["definitions"]
    assert real.resolved == {"metric": result["metric"], "scope": result["scope"]}


def test_ac_m2_11_model_sees_meanings_not_the_ledger(ask, ledger_names) -> None:
    """모델에게 가는 요청에는 뜻풀이와 관계만 있고 원장의 표와 열 이름은 없다."""
    asked = ask("Q1", "Q2", "Q3")
    assert len(asked.requests) == 6
    for request in asked.requests:
        body = json.dumps(request["body"], ensure_ascii=False)
        # 표의 이름(ledger.budgets)과 패키지가 기초 지표에 적은 출처의 이름
        assert [name for name in ledger_names.qualified if name in body] == []
        # 붙인 뜻풀이에는 표와 열의 이름이 낱말로도 없다. 정의의 id(metric.allocated)는
        # 약속된 이름이고 열의 이름과 글자가 겹치므로 id 뒤의 글만 본다.
        told = given(request)
        words = set(re.findall(r"[a-z_]+", " ".join(told.texts.values())))
        assert words & ledger_names.bare == set()
        # 대조군: 뜻풀이와 관계는 간다.
        assert "식: 편성 - 집행 - 약정" in told.texts["metric.available_balance"]
        assert "가리키는 지표: 가용 잔액" in told.texts["term.balance"]
