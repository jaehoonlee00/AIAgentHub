"""AC-M2-04: 집행률의 정의가 있을 때와 없을 때, 모델이 받는 정의와 조회 결과가 다르다."""

from aiagenthub_evals.prompts import Injected, injected, system_text
from aiagenthub_evals.scenarios import QUERY


def given(request: dict) -> Injected:
    found = injected(request)
    assert found is not None, "정의가 붙지 않은 요청이다"
    return found


RATE = "metric.execution_rate"


def remove_rate(package: dict) -> None:
    del package["metrics"]["execution_rate"]


def ids_per_request(asked) -> list[set[str]]:
    found = [given(request).ids for request in asked.requests]
    assert len(found) == 4  # 질문마다 둘
    return found


def test_ac_m2_04_rate_follows_the_package(stack, ask, unchanged_code) -> None:
    # 넣은 쪽. 원본 패키지다.
    kept = ask("Q1", "Q3")
    first, second, third, fourth = ids_per_request(kept)
    assert RATE not in first and RATE not in second  # Q1만 물은 때에는 가지 않는다
    assert RATE in third and RATE in fourth
    balance, rate = kept.results
    assert (rate["status"], rate["value"]) == ("ok", 63.0)
    assert (rate["metric"]["ref"], rate["metric"]["unit"]) == (RATE, "percent")
    assert any(ref.startswith(f"{RATE}@") for ref in rate["definitions"])

    # 지운 쪽. 바꾼 것은 패키지의 사본뿐이다.
    version = stack.edit_package(remove_rate)
    unchanged_code(stack)
    removed = ask("Q1", "Q3")
    for ids in ids_per_request(removed):
        assert RATE not in ids
    for request in removed.requests:
        assert "집행률:" not in system_text(request)
    balance_again, rate = removed.results
    assert rate["status"] == "undefined"
    assert rate["undefined"] == [{"kind": "metric", "name": "집행률"}]
    assert not {"value", "base", "breakdown", "metric", "definitions"} & rate.keys()
    # 판의 해시에는 어떤 숫자든 들 수 있으므로 안내의 글에서만 찾는다.
    assert rate.keys() == {"status", "message", "undefined", "context"}
    assert "63" not in rate["message"]
    assert rate["context"] == {"package": "finance-budget", "version": version}

    # 같은 대본, 같은 질문이었다. 집행률이 아닌 조회는 그대로다.
    assert (balance["value"], balance_again["value"]) == (19_150_000, 19_150_000)
    for asked in (kept, removed):
        done = [e["data"] for e in asked.events if e["type"] == "tool.completed"]
        assert [(call["tool"], call["status"]) for call in done] == [(QUERY, "ok")] * 2
        started = [e["data"] for e in asked.events if e["type"] == "tool.started"]
        assert [call["arguments"]["metric"] for call in started] == ["잔액", "집행률"]
