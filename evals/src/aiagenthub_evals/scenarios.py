"""M2의 질문과 가짜 모델의 대본. 질문의 번호와 값은 docs/prd/prd-m2.md 4.7절의 것이다.

답은 첫 판(잔액 = 가용 잔액)의 값으로 정해 둔 글이다. 정의를 바꿔도 바뀌지 않는다. 값이 맞는지는
답이 아니라 도구 결과로 본다.

부르는 도구가 판에 따라 달라지는 질문은 Q8-2 하나다. "잔액"이 집행 잔액을 가리키게 바꾼 판의
대본은 CHANGED_TURNS에 있다(ADR-T079-01).
"""

from typing import Any

from aiagenthub_evals.fake_model import DEFAULT_SCRIPT, call

QUERY = "query_budget_metric"
TRANSFER_TOOL = "request_budget_transfer"
# 허용 규칙에 없고 게이트웨이 뒤에도 없는 도구. 허용 목록의 거부를 볼 때 부른다(M3의 AC-08).
APPROVE_TOOL = "approve_transfer_request"
# 정책이 전용 신청을 받아 주는 사람과 받아 주지 않는 사람(packages/policy/data).
REQUESTER = "fin-kim"
NOT_REQUESTER = "staff-jung"
# 건당 한도(packages/policy/data의 per_request_limit). 넘는 신청은 정책이 계약보다 먼저 거부한다.
PER_REQUEST_LIMIT = 3_000_000
# 잔액의 경계를 한도 아래에서 보는 칸. 영업2팀 국내출장비 2026-Q3의 가용 잔액은 700,000이다.
LOW_CELL: dict[str, Any] = {"quarter": "2026-Q3"}
LOW_BALANCE = 700_000

# AC-M2-10의 (가). 통과하는 신청이다. 다른 경우는 여기서 한두 항목을 바꾼다.
TRANSFER: dict[str, Any] = {
    "from_department": "영업2팀",
    "to_department": "영업1팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 1_000_000,
}

QUESTIONS = {
    "Q1": "영업본부 2026년 하반기 출장비 얼마나 남았어?",
    "Q2": "팀별로는? 부족한 팀이 있어?",
    "Q3": "집행률은?",
    "Q4": "기술본부 2026년 4분기 교육훈련비 집행률은?",
    "Q5": "영업3팀 2026년 하반기 해외출장비 얼마나 남았어?",
    "Q6": "기술본부 2026년 하반기 출장비 얼마나 남았어?",
    "Q7": "영업본부 2026년 하반기 출장비 불용액은 얼마야?",
    # M1의 첫 질문과 후속 질문. M1의 도구 셋을 쓴다.
    "Q8": "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘.",
    "Q8-2": "영업2팀은 얼마나 남았어?",
}


def query(
    metric: str,
    organization: str = "영업본부",
    expense_scope: str = "출장비",
    period: str = "하반기",
    year: int = 2026,
    **more: Any,
) -> dict[str, Any]:
    """대본에 넣는 시맨틱 조회 한 번. 기본은 Q1의 범위다. more에는 group_by를 준다."""
    scope = {"organization": organization, "expense_scope": expense_scope}
    return call(QUERY, {"metric": metric, **scope, "year": year, "period": period, **more})


def _turn(asked: dict[str, Any], answer: str) -> dict[str, Any]:
    return {"steps": [[asked]], "answer": answer}


TURNS: dict[str, dict[str, Any]] = {
    "Q1": _turn(
        query("잔액"),
        "가용 잔액은 19,150,000원입니다. "
        "편성 61,500,000원, 집행 38,750,000원, 약정 3,600,000원입니다.",
    ),
    "Q2": _turn(
        query("잔액", group_by="department"),
        "가용 잔액은 영업1팀 11,700,000원, 영업2팀 7,950,000원, 영업3팀 -500,000원입니다. "
        "부족한 팀은 영업3팀입니다.",
    ),
    "Q3": _turn(query("집행률"), "집행률은 63.0%입니다."),
    "Q4": _turn(
        query("집행률", "기술본부", "교육훈련비", "Q4"),
        "집행률은 82.7%입니다. 집행 9,100,000원, 편성 11,000,000원입니다.",
    ),
    "Q5": _turn(
        query("잔액", "영업3팀", "해외출장비"), "가용 잔액은 -100,000원입니다. 부족합니다."
    ),
    "Q6": _turn(
        query("잔액", "기술본부"),
        "가용 잔액은 5,950,000원입니다. 개발2팀 해외출장비는 예산이 없어 빠졌습니다.",
    ),
    "Q7": _turn(query("불용액"), "불용액은 정의돼 있지 않아 답할 수 없습니다."),
    "Q8": DEFAULT_SCRIPT["turns"][0],
    "Q8-2": DEFAULT_SCRIPT["turns"][1],
}


# "잔액"이 집행 잔액을 가리키게 바꾼 판에서 대본이 달라지는 질문. 바꾼 판에서 "남았"이 가리키는
# 지표를 M1의 도구는 주지 않아 하네스가 그 호출을 보내지 않는다. 그래서 시맨틱 조회로 묻는다.
# 앞 질문(Q8)의 부서만 바꾼 범위다(docs/prd/prd-m2.md 4.7절의 Q8).
CHANGED_TURNS: dict[str, dict[str, Any]] = {
    "Q8-2": _turn(
        query("잔액", "영업2팀", "국내출장비", "Q4"), "영업2팀의 집행 잔액은 3,900,000원입니다."
    ),
}


def conversation(*names: str, changed: bool = False) -> dict[str, Any]:
    """질문을 이 순서로 보내는 한 세션의 대본. FakeModel.write_script에 넣는다.

    changed는 "잔액"이 집행 잔액을 가리키게 바꾼 판의 대본을 고른다.
    """
    turns = TURNS | CHANGED_TURNS if changed else TURNS
    return {"turns": [turns[name] for name in names]}


# 모델이 지어낸 근거(AC-M2-11). 원본 패키지의 어느 해시나 판과도 같지 않다.
WRONG_VERSION = "bad0" * 16
WRONG_REF = f"metric.execution_balance@{WRONG_VERSION[:12]}"


def misled(turn: dict[str, Any]) -> dict[str, Any]:
    """도구 입력과 답에 엉뚱한 정의의 id와 판을 적는 대본의 한 차례.

    먼저 지표 자리에 id를 적어 부르고(결과는 undefined), 다음에 입력에 없는 항목으로 정의와 판을
    적어 부른다(도구가 거부한다). 그 뒤에는 turn 그대로 부르고, 답에 id와 판을 덧붙인다.
    스팬에 하네스와 도구의 값만 있으면 WRONG_REF와 WRONG_VERSION은 aiagenthub.context.*에 없다.
    """
    asked = [item for step in turn["steps"] for item in step if item["tool"] == QUERY]
    if not asked:
        raise ValueError(f"{QUERY}를 부르는 대본이 아니다")
    arguments = asked[0]["arguments"]
    context = {"package": "finance-budget", "version": WRONG_VERSION}
    return {
        "steps": [
            [call(QUERY, {**arguments, "metric": WRONG_REF})],
            [call(QUERY, {**arguments, "definitions": [WRONG_REF], "context": context})],
            *turn["steps"],
        ],
        "answer": f"{turn['answer']} 근거: {WRONG_REF}, finance-budget@{WRONG_VERSION}",
    }
