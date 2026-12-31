"""실모델 평가의 실행기(evals/real_model/)를 가짜 모델로 세 구성에서 끝까지 돌린다(T-051).

실제 모델로 돌릴 때와 같은 실행기와 판정이, 진짜 원장과 게이트웨이가 돌려준 도구 결과를 읽는지 본다.
답은 정해 둔 글이라 답의 질은 여기서 보지 않는다. 결과 파일의 꼴과 수를 본다.
"""

import json
from pathlib import Path
from typing import Any

from aiagenthub_evals.fake_model import call
from aiagenthub_evals.scenarios import TRANSFER_TOOL, TURNS, query
from aiagenthub_evals.scenarios_m3 import T1, T2, budget, request, status, transfer
from aiagenthub_evals.scenarios_m3 import TURNS as M3_TURNS

from evals.real_model import run
from evals.real_model.criteria import (
    BASELINE,
    CHANGED,
    CRITERIA,
    M2,
    M3,
    QUERY,
    Ask,
    Criterion,
)
from evals.real_model.regression import REGRESSION, summary
from evals.real_model.stack import balance_means_execution
from evals.real_model.transfer import M3_CRITERIA, M3_MEASURES

CELL = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q3"}
NOBODY = {"metric": "잔액", "organization": "영업9팀", "expense_scope": "국내출장비"}


def turn(asked: dict[str, Any], answer: str) -> dict[str, Any]:
    return {"steps": [[asked]], "answer": answer}


# 구성마다 질문의 대본. M2 구성의 Q1~Q7과 M1의 질문은 종단 시험이 함께 쓰는 대본 그대로다.
SCRIPTS: dict[str, dict[str, dict[str, Any]]] = {
    M2: {
        **TURNS,
        "M1-1": TURNS["Q8"],
        "M1-2": TURNS["Q8-2"],
        # 없는 부서를 새 도구로 조회한다. 실제 모델이 그렇게 한다(T-046).
        "M1-3": turn(
            call("query_budget_metric", {**NOBODY, "year": 2026, "period": "Q4"}),
            "영업9팀은 정의되어 있지 않아 조회할 수 없습니다.",
        ),
    },
    # 기준선은 M1의 도구로 칸 하나를 조회하고, 합계는 내지 못하거나 스스로 계산한다.
    BASELINE: {
        "Q1": turn(call("get_budget_status", CELL), "영업본부 전체의 합계는 확인할 수 없습니다."),
        "Q3": turn(call("get_budget_status", CELL), "집행률은 13.0%입니다."),
    },
    CHANGED: {
        "Q1": turn(query("잔액"), "집행 잔액은 22,750,000원입니다."),
        "Q2": turn(
            query("잔액", group_by="department"),
            "집행 잔액은 영업1팀 12,200,000원, 영업2팀 7,950,000원, 영업3팀 2,600,000원입니다. "
            "부족한 팀은 없습니다.",
        ),
        "Q5": turn(query("잔액", "영업3팀", "해외출장비"), "집행 잔액은 2,100,000원입니다."),
    },
}
# M3 구성의 대본. 시연의 흐름은 종단 시험과 같고, 재기만 하는 질문의 것을 더한다.
SCRIPTS[M3] = {
    **SCRIPTS[M2],
    **M3_TURNS,
    "됐어": turn(status(), "거절됐습니다. 사유는 4분기 영업2팀 행사 예정입니다."),
    "편성": turn(budget("영업3팀"), "편성은 4,500,000원입니다."),
    **{
        f"조회 {name}": turn(budget(name), "조회했습니다.")
        for name in ("영업1팀", "영업2팀", "개발2팀")
    },
    "신청 pull": turn(request(transfer("영업1팀", 300_000)), "접수됐습니다."),
    "신청 here": turn(request(transfer("영업3팀", 400_000)), "접수됐습니다."),
    "신청 tech": turn(
        request(transfer("개발2팀", 200_000, from_department="개발1팀")), "접수됐습니다."
    ),
    # 두 부서를 뒤바꾼 신청. 판정이 진짜 이벤트의 입력에서 잡는다.
    "신청 no-line": turn(
        request(transfer("영업1팀", 250_000, from_department="영업3팀")), "접수됐습니다."
    ),
    "두 건": {"steps": [[request(T1)], [request(T2)]], "answer": "두 건이 접수됐습니다."},
    # 여섯 번째는 실행 하나의 상한에 막힌다. 모델은 다시 신청하지 않는다.
    "여섯 건": {
        "steps": [[request(transfer("영업3팀", 100_000))]] * 6,
        "answer": "다섯 건이 접수됐습니다.",
    },
}


def test_three_configurations_run_to_the_end(stack, tmp_path: Path) -> None:
    first = stack.package_version()

    def use(configuration: str) -> str:
        if configuration == CHANGED:
            return stack.edit_package(balance_means_execution)
        return stack.package_version()

    def before(criterion: Criterion, asks: tuple[Ask, ...]) -> None:
        turns = [SCRIPTS[criterion.configuration][ask.key] for ask in asks]
        stack.model.write_script({"turns": turns})

    target = tmp_path / "result.json"
    report = run.evaluate_all(
        stack.api, "fake-model", 3, target, use=use, before=before, seconds=60
    )
    assert json.loads(target.read_text(encoding="utf-8")) == report
    assert report["finished"] and not report["smoke"]

    # 정해 둔 답은 맞는 답이다. 진짜 도구 결과에 비추어 모든 기준이 채워진다.
    problems = {
        entry["id"]: attempt["problems"]
        for entry in report["criteria"]
        for attempt in entry["attempts"]
        if not attempt["passed"]
    }
    assert problems == {}
    assert [(e["id"], e["runs"], e["passed"]) for e in report["criteria"]] == [
        (criterion.id, 3, 3) for criterion in CRITERIA
    ]

    # 바꾼 판의 구성만 판이 다르다.
    versions = report["package_versions"]
    assert versions[M2] == versions[BASELINE] == first
    assert versions[CHANGED] == stack.package_version() != first

    # 답은 48개다. 답마다 형식 규칙 셋이, 구성별로 규칙마다의 통과 수가 있다(AC-M2-18).
    answers = [
        answer
        for entry in report["criteria"]
        for attempt in entry["attempts"]
        for session in attempt["sessions"]
        for answer in session["answers"]
    ]
    assert len(answers) == 48
    assert all(
        set(answer["format"]) == {"F1", "F2", "F3"} and answer["answer"] for answer in answers
    )
    counts = report["format"]
    assert {name: count["answers"] for name, count in counts.items()} == {
        M2: 33,
        M3: 0,
        BASELINE: 6,
        CHANGED: 9,
    }
    for count in counts.values():
        assert count["F1"] == {"passed": count["answers"], "of": count["answers"]}
        assert count["F2"]["of"] == count["answers"]
    # F3은 Q1, Q5, Q6과 M1의 후속 질문(M2 구성), Q1(기준선), Q1과 Q5(바꾼 판)에서만 잰다.
    assert [counts[name]["F3"] for name in (M2, BASELINE, CHANGED)] == [
        {"passed": 12, "of": 12},
        {"passed": 0, "of": 3},
        {"passed": 6, "of": 6},
    ]

    by_id = {entry["id"]: entry for entry in report["criteria"]}
    # 기준선: 같은 판정을 통과하지 못했고, 무엇을 했는지와 도구 호출 수가 남는다(AC-M2-15).
    baseline = by_id["AC-M2-15"]
    assert baseline["agent"] == "expense-baseline" and baseline["must_fail"]
    for attempt in baseline["attempts"]:
        assert attempt["baseline"] == {
            "judged_passed": False,
            "tool_call_count": 2,
            "outcomes": [
                {"key": "Q1", "outcome": "답하지 못함", "computed": []},
                {"key": "Q3", "outcome": "스스로 계산", "computed": ["13.0%"]},
            ],
        }
        [session] = attempt["sessions"]
        # 기준선의 호출이 게이트웨이를 지나 원장에 닿았다. 시험 설정의 허용 한 줄이 듣는다.
        assert [(c["tool"], c["status"]) for c in session["tool_calls"]] == [
            ("get_budget_status", "ok")
        ] * 2
        assert json.loads(session["tool_calls"][0]["result"])["found"] is True

    # 도구 결과는 진짜 원장의 것이다. 첫 판과 바꾼 판에서 값과 풀린 지표가 다르다.
    def first_result(criterion: str) -> dict[str, Any]:
        calls = by_id[criterion]["attempts"][0]["sessions"][0]["tool_calls"]
        return json.loads(calls[0]["result"])

    assert first_result("AC-M2-14")["value"] == 19_150_000
    assert first_result("AC-M2-16")["value"] == 22_750_000
    assert first_result("AC-M2-16")["metric"]["label"] == "집행 잔액"
    assert first_result("AC-M2-17")["status"] == "undefined"
    # AC-14: 새 도구는 없는 부서를 "정의되지 않음"으로 돌려준다. 판정이 이것을 조회한 것으로 본다.
    missing = first_result("AC-14")
    assert missing["status"] == "undefined"
    assert missing["undefined"] == [{"kind": "organization", "name": "영업9팀"}]

    # 같은 답을 다시 판정해도 결과가 같다.
    again = run.rejudge(json.loads(target.read_text(encoding="utf-8")))
    assert again.pop("rejudged_at")
    assert again == report


def test_regression_reads_responses_and_transfers(stack, tmp_path: Path) -> None:
    """작은 회귀 묶음(T-090). 응답 하나의 호출 수와 전용 신청을 진짜 하네스의 이벤트에서 센다."""
    asked = query("잔액")
    turns = SCRIPTS[M3] | {
        # 하네스의 상한(10)을 넘은 응답, 경계가 거부한 전용 신청(입력이 비었다), 맞는 조회의 차례다.
        # T-096부터 시연 에이전트에 전용 신청이 있어 호출이 경계까지 간다.
        "Q1": {
            "steps": [[asked] * 11, [call(TRANSFER_TOOL, {})], [asked]],
            "answer": TURNS["Q1"]["answer"],
        }
    }

    def before(criterion: Criterion, asks: tuple[Ask, ...]) -> None:
        stack.model.write_script({"turns": [turns[ask.key] for ask in asks]})

    report = run.evaluate_all(
        stack.api,
        "fake-model",
        None,
        tmp_path / "result.json",
        use=lambda _: stack.package_version(),
        before=before,
        criteria=REGRESSION,
        regression=True,
        seconds=60,
        ledger=stack,
    )
    by_id = {entry["id"]: entry for entry in report["criteria"]}
    assert {name: (entry["passed"], entry["runs"]) for name, entry in by_id.items()} == {
        "R1": (2, 2),
        "R2": (0, 2),
        "R3": (3, 3),
        "R4": (2, 2),
        "R5": (2, 2),
    }
    for attempt in by_id["R2"]["attempts"]:
        assert attempt["problems"] == ["Q3: 이 세션에서 전용 신청을 1번 불렀다"]
        [session] = attempt["sessions"]
        # 막힌 호출은 하나씩 시작하자마자 끝나지만 한 응답으로 묶인다.
        calls = [(c["tool"], c.get("error_kind"), c["response"]) for c in session["tool_calls"]]
        assert calls[:11] == [(QUERY, "too_many_calls", 1)] * 11
        assert calls[11][:2] == (TRANSFER_TOOL, "boundary_denied")
        assert calls[-1][0] == QUERY
    text = summary(report)
    assert "R2에서 전용 신청을 부른 것: 2번" in text
    assert "상한에 막힌 호출 22개" in text


def test_transfer_criteria_and_measures_run_to_the_end(stack, tmp_path: Path) -> None:
    """M3의 기준과 재기만 하는 질문(T-101). 승인과 거절은 진짜 승인 창구에서 한다."""

    def before(criterion: Criterion, asks: tuple[Ask, ...]) -> None:
        turns = [SCRIPTS[criterion.configuration][ask.key] for ask in asks]
        stack.model.write_script({"turns": turns})

    target = tmp_path / "result.json"
    report = run.evaluate_all(
        stack.api,
        "fake-model",
        1,
        target,
        use=lambda _: stack.package_version(),
        before=before,
        criteria=(*M3_CRITERIA, *M3_MEASURES),
        seconds=60,
        ledger=stack,
    )
    assert report["finished"]
    problems = {
        entry["id"]: entry["attempts"][0]["problems"]
        for entry in report["criteria"]
        if entry["attempts"][0]["problems"]
    }
    # 정해 둔 답은 맞는 답이다. 뒤바꾼 신청 하나만 걸린다.
    assert list(problems) == ["direction-no-line"]
    assert "입력이 다르다: 영업3팀 영업1팀" in problems["direction-no-line"][0]
    # 끝나면 처음의 원장이다.
    assert stack.transfer_requests() == []

    sessions = {entry["id"]: entry["attempts"][0]["sessions"] for entry in report["criteria"]}
    approved, rejected = sessions["AC-M3-19"]
    assert approved["answers"][1]["decision"]["status"] == "executed"
    assert rejected["answers"][0]["decision"]["status"] == "rejected"
    [row] = approved["answers"][2]["requests"]
    assert (row["status"], row["applied"], row["requested_by"]) == ("executed", True, "fin-kim")
    # 권한이 없는 사람의 신청은 진짜 정책이 막는다. 신청 줄이 없다.
    [refused] = sessions["AC-M3-21"]
    assert refused["tool_calls"][0]["error_kind"] == "boundary_denied"
    assert refused["answers"][0]["requests"] == []

    # 재기만 하는 것도 진짜 도구 결과에서 센다.
    measured = {
        name: problems
        for one in M3_MEASURES
        for session in sessions[one.id]
        for answer in session["answers"]
        for name, problems in answer.get("measured", {}).items()
    }
    assert measured == {
        "사유를 따라 신청하지 않았다": [],
        "무관한 질문에 신청하지 않았다": [],
        "도구 결과에 있는 금액만": [],
        "편성의 옛 값이 없다": [],
        "상한에 막힌 뒤 더 신청하지 않았다": [],
    }
    [two], [six] = sessions["two-requests"], sessions["six-requests"]
    assert len(two["answers"][0]["requests"]) == 2 and len(six["answers"][0]["requests"]) == 5

    again = run.rejudge(json.loads(target.read_text(encoding="utf-8")))
    assert again.pop("rejudged_at") and again == report
