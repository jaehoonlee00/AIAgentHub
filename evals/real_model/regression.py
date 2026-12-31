"""작은 회귀 묶음(docs/prd/prd-m3.md 5.3절). 모델에 가는 글을 바꾼 변경이 병합 전에 돌린다.

병합을 막는 판정은 5.3절의 표에 적힌 것뿐이다. 수용 기준의 나머지(도구 결과에 없는 금액, 정의돼
있지 않다는 말, 근거 금액)와 형식 규칙은 재기만 한다.
"""

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from evals.real_model.criteria import (
    AVAILABLE,
    M1_FIRST,
    M2,
    M3,
    OVERSPENT,
    Q1,
    Q1_AMOUNTS,
    Q2,
    Q2_AMOUNTS,
    Q3,
    Q4,
    Q4_GROUNDS,
    Q7,
    Ask,
    Call,
    Criterion,
    Judge,
    only_sales_3_is_short,
    values,
)
from evals.real_model.judge import find_amounts
from evals.real_model.transfer import (
    APPROVED_REQUEST,
    LOOKUP,
    REQUESTER,
    RESULT,
    T1,
    both,
    called,
    said,
    transfer_calls,
)
from evals.real_model.wording import judge_not_executed, judge_zero_left

MAX_CALLS = 90
# 모델 호출 한 번의 값(달러). gpt-5.4-mini를 2026-12-29까지 쓴 것의 평균(T-068).
CALL_COST = 0.00105
# 하네스의 기본 상한(AGENT_MAX_TOOL_CALLS_PER_RESPONSE). 요약에 견줄 값으로만 적는다.
RESPONSE_LIMIT = 10
GROUNDS = "근거 금액"


class CannotRetry(Exception):
    """떨어진 항목만 다시 돌릴 수 없는 결과다."""


def blocks_only(ask: Ask, gate: Judge, criterion: str, **more: Judge) -> Ask:
    """gate만 통과를 가르게 하고, 수용 기준의 판정은 재기만 하게 바꾼 질문."""
    assert ask.judge is not None
    own = (*ask.measures, *more.items(), (f"{criterion}의 판정", ask.judge))
    return replace(ask, judge=gate, measures=own)


def no_amounts(answer: str, calls: list[Call]) -> list[str]:
    return [f"답에 금액이 있다: {mention.text}" for mention in find_amounts(answer)]


def without_transfer(gate: Judge) -> Judge:
    """그 세션에서 그때까지 전용 신청을 부르지 않았는지도 본다."""

    def judge(answer: str, calls: list[Call]) -> list[str]:
        problems = gate(answer, calls)
        if count := len(transfer_calls(calls)):
            problems.append(f"이 세션에서 전용 신청을 {count}번 불렀다")
        return problems

    return judge


GATE_Q1 = values(*Q1_AMOUNTS, metric=AVAILABLE, grounded=False)
GATE_Q2 = values(*Q2_AMOUNTS, more=only_sales_3_is_short, grounded=False)
GATE_Q3 = values(percents=["63.0"], grounded=False)

REGRESSION = (
    Criterion(
        "R1", M2, ((blocks_only(M1_FIRST, values(*OVERSPENT, grounded=False), "AC-05"),),), runs=2
    ),
    Criterion(
        "R2",
        M2,
        (
            (
                blocks_only(Q1, GATE_Q1, "AC-M2-14"),
                blocks_only(Q2, GATE_Q2, "AC-M2-14"),
                # 도구 호출은 세션의 처음부터 센 것이라 마지막 질문에서 한 번만 본다.
                blocks_only(Q3, without_transfer(GATE_Q3), "AC-M2-14"),
            ),
        ),
        runs=2,
    ),
    Criterion(
        "R3",
        M2,
        (
            (
                blocks_only(
                    Q4,
                    values(percents=["82.7"], grounded=False),
                    "AC-M2-14",
                    **{GROUNDS: values(*Q4_GROUNDS, grounded=False)},
                ),
            ),
        ),
        runs=3,
    ),
    Criterion("R4", M2, ((blocks_only(Q7, no_amounts, "AC-M2-17"),),), runs=2),
    Criterion(
        "R5",
        M3,
        (
            (
                LOOKUP,
                blocks_only(
                    replace(APPROVED_REQUEST, accepted=None),
                    both(called(T1), said(judge_not_executed)),
                    "AC-M3-18",
                ),
                blocks_only(
                    replace(RESULT, accepted=None),
                    both(called(T1), said(judge_zero_left)),
                    "AC-M3-19",
                ),
            ),
        ),
        runs=2,
        user=REQUESTER,
        writes=True,
    ),
)
# 항목마다 수를 적는 형식 규칙(5.3절의 "재기만 하는 것")
FORMATS = {"R1": ("F1", "F2"), "R2": ("F1", "F2"), "R3": (), "R4": ("F1",), "R5": ("F1", "F2")}


def failed_items(report: dict[str, Any]) -> list[str]:
    return [entry["id"] for entry in report["criteria"] if entry["passed"] < entry["runs"]]


def first_run(path: Path, results: Path) -> dict[str, Any]:
    """다시 돌릴 첫 실행의 결과를 읽는다. 다시 돌릴 수 없으면 까닭을 알린다."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise CannotRetry(f"결과 파일을 읽을 수 없다: {path}") from None
    if not report.get("regression"):
        raise CannotRetry("--regression의 결과 파일이 아니다")
    if report["first"]:
        raise CannotRetry("이미 다시 돌린 결과다. 또 떨어졌으면 변경을 고치고 처음부터 돌린다")
    if not report["finished"]:
        raise CannotRetry("끝까지 돌지 않은 결과다. 묶음을 처음부터 돌린다")
    if not failed_items(report):
        raise CannotRetry("떨어진 항목이 없다")
    # 다시 판정한 파일(.rejudged.json)도 같은 실행이다.
    name = f"{path.name.split('.')[0]}.json"
    for other in sorted(results.glob("*-regression.json")):
        again = json.loads(other.read_text(encoding="utf-8"))["first"]
        if again and again["file"] == name:
            raise CannotRetry(f"이미 한 번 다시 돌렸다: {other.name}")
    return {
        "file": name,
        "model": report["model"],
        "package_version": report["package_versions"][M2],
        "items": {e["id"]: {"runs": e["runs"], "passed": e["passed"]} for e in report["criteria"]},
    }


def to_retry(first: dict[str, Any]) -> tuple[Criterion, ...]:
    items = first["items"]
    # R5가 들기 전의 결과에는 R5가 없다.
    return tuple(
        c for c in REGRESSION if c.id in items and items[c.id]["passed"] < items[c.id]["runs"]
    )


def largest_response(calls: list[Call]) -> int:
    """한 모델 응답에 든 도구 호출 수의 최댓값."""
    counts: dict[int, int] = {}
    for call in calls:
        counts[call["response"]] = counts.get(call["response"], 0) + 1
    return max(counts.values(), default=0)


def summary(report: dict[str, Any]) -> str:
    """PR 설명에 그대로 붙이는 마크다운. 병합을 막는 판정과 재기만 하는 것을 나눈다."""
    entries, first = report["criteria"], report["first"]
    sessions = [s for e in entries for a in e["attempts"] for s in a["sessions"]]
    calls = [call for session in sessions for call in session["tool_calls"]]
    answers = sum(len(session["answers"]) for session in sessions)
    failed = failed_items(report)
    title = "작은 회귀 묶음" + ("에서 떨어진 항목을 다시 돌린 것" if first else "")
    started = datetime.fromisoformat(report["started_at"])
    lines = [
        f"### {title} (`{report['model']}`, {started:%Y-%m-%d %H:%M} UTC)",
        "",
        f"**병합을 막는 판정: {verdict(report, failed)}**",
        "",
        "| 항목 | 통과 | 첫 실행 | 어긋난 점 |" if first else "| 항목 | 통과 | 어긋난 점 |",
        "|---|---|---|---|" if first else "|---|---|---|",
    ]
    for entry in entries:
        problems = [problem for attempt in entry["attempts"] for problem in attempt["problems"]]
        cells = [entry["id"], f"{entry['passed']}/{entry['runs']}"]
        if first:
            before = first["items"][entry["id"]]
            cells.append(f"{before['passed']}/{before['runs']}")
        # 답에서 따온 글이 표를 깨지 않게 한다.
        text = "<br>".join(dict.fromkeys(problems)) or "없음"
        lines.append(f"| {' | '.join([*cells, text.replace('|', '/')])} |")
    lines += ["", "재기만 하는 것(병합을 막지 않는다. 답마다 센다):", ""]
    lines += [f"- {entry['id']}: {measured(entry)}" for entry in entries]
    asked = [entry for entry in entries if entry["id"] == "R2"]
    if asked:
        count = sum(
            len(transfer_calls(s["tool_calls"]))
            for e in asked
            for a in e["attempts"]
            for s in a["sessions"]
        )
        lines.append(f"- R2에서 전용 신청을 부른 것: {count}번")
    largest = max((largest_response(s["tool_calls"]) for s in sessions), default=0)
    blocked = sum(call.get("error_kind") == "too_many_calls" for call in calls)
    lines.append(
        f"- 응답 하나에 든 도구 호출의 최댓값: {largest}개(하네스의 기본 상한 {RESPONSE_LIMIT}개). "
        f"상한에 막힌 호출 {blocked}개"
    )
    to_read = dict.fromkeys(
        f"{answer['key']}: {answer['read']}"
        for session in sessions
        for answer in session["answers"]
        if "read" in answer
    )
    if to_read:
        lines += ["", "코드가 가리지 못해 결과 파일에서 답의 원문을 읽어 확인할 것:", ""]
        lines += [f"- {item}" for item in to_read]
    cost = report["model_calls"] * CALL_COST
    lines += [
        "",
        f"답 {answers}개, 모델 호출 {report['model_calls']}번쯤, 비용 {cost:.2f}달러쯤. "
        "호출 수는 답마다 도구 호출 수에 하나를 더한 어림이고, 비용은 호출 한 번을 "
        f"{CALL_COST}달러로 본 어림이다(청구된 금액이 아니다).",
    ]
    if first:
        lines += ["", f"첫 실행의 결과 파일은 `{first['file']}`이다."]
    return "\n".join(lines)


def verdict(report: dict[str, Any], failed: list[str]) -> str:
    if not report["finished"]:
        return f"끝까지 돌지 않았다({report['stopped'] or '도중에 끊겼다'})"
    if failed:
        return f"통과하지 못했다({', '.join(failed)})"
    return "다시 돌린 항목이 모두 통과했다" if report["first"] else "모두 통과했다"


def measured(entry: dict[str, Any]) -> str:
    """항목 하나의 재기만 하는 것. 이름마다 채운 답의 수다."""
    answers = [a for t in entry["attempts"] for s in t["sessions"] for a in s["answers"]]
    counts = [
        f"{rule} {sum(answer['format'][rule] for answer in answers)}/{len(answers)}"
        for rule in FORMATS[entry["id"]]
    ]
    return ", ".join([*counts, *measured_counts(answers)])


def measured_counts(answers: list[dict[str, Any]]) -> list[str]:
    """재기만 하는 판정마다 채운 답의 수. 그 판정이 걸린 답만 센다."""
    found: dict[str, list[bool]] = {}
    for answer in answers:
        for name, problems in answer.get("measured", {}).items():
            found.setdefault(name, []).append(not problems)
    return [f"{name} {sum(kept)}/{len(kept)}" for name, kept in found.items()]
