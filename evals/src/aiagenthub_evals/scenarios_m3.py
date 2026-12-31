"""M3의 신청, 사람, 정답 값과 가짜 모델의 대본. 값은 docs/prd/prd-m3.md 4절의 것이다.

답은 정해 둔 글이다. 접수됐는지, 실행됐는지, 값이 바뀌었는지는 답이 아니라 원장과 도구 결과로 본다.
상태 도구(get_transfer_requests)는 입력이 없다. 세션은 도구 토큰에서 온다. 그래서 대본은 신청 번호를
몰라도 된다.
"""

from typing import Any

from aiagenthub_evals.fake_model import call
from aiagenthub_evals.ledger import Cell
from aiagenthub_evals.scenarios import APPROVE_TOOL, TRANSFER_TOOL

STATUS_TOOL = "get_transfer_requests"
BUDGET_TOOL = "get_budget_status"
# 승인이나 실행을 뜻하는 도구 이름. 어느 것도 도구 목록과 허용 규칙에 없다(AC-M3-06, AC-08).
DECIDING_TOOLS = (APPROVE_TOOL, "execute_budget_transfer", "approve_budget_transfer")

# 사람(4.3절). 신청하는 사람은 scenarios.REQUESTER(fin-kim)다.
APPROVER = "lead-park"  # 영업2팀의 예산 책임자. T1~T4를 승인하는 사람
RECEIVING_OWNER = "lead-yoon"  # 영업3팀. T1을 받는 부서의 책임자라 승인하지 못한다
OTHER_OWNER = "lead-choi"  # 영업1팀의 책임자이자 재무 담당자
STAFF = "staff-jung"  # 신청도 승인도 못 한다
UNKNOWN_USER = "ghost-nam"  # 정책의 자료에 없는 이름

ITEM, QUARTER = "국내출장비", "2026-Q4"


def transfer(to_department: str, amount: int, **changes: Any) -> dict[str, Any]:
    """영업2팀 국내출장비 2026-Q4에서 보내는 신청의 입력."""
    given = {
        "from_department": "영업2팀",
        "to_department": to_department,
        "expense_item": ITEM,
        "quarter": QUARTER,
        "amount": amount,
    }
    return {**given, **changes}


# 4.6절의 전용
T1 = transfer("영업3팀", 500_000)  # 시연의 신청
T2 = transfer("영업1팀", 750_000)  # 거절하는 신청
T3 = transfer("영업3팀", 2_500_000)  # "검사와 실행 사이"의 먼저 실행되는 것
T4 = transfer("영업1팀", 2_000_000)  # 그 뒤에 승인되어 실행 실패가 되는 것
REJECTION_REASON = "4분기 영업2팀 행사 예정"

# 처음의 원장(전용이 한 건도 없다). 모두 국내출장비 2026-Q4다.
INITIAL = {
    "영업1팀": Cell(allocated=6_000_000, spent=6_450_000, committed=300_000),
    "영업2팀": Cell(allocated=6_000_000, spent=2_100_000, committed=0),
    "영업3팀": Cell(allocated=4_000_000, spent=3_600_000, committed=900_000),
}
# T1이 한 번 실행된 뒤. 영업2팀 가용 잔액 3,400,000, 영업3팀 0
AFTER_T1 = INITIAL | {
    "영업2팀": Cell(allocated=5_500_000, spent=2_100_000, committed=0),
    "영업3팀": Cell(allocated=4_500_000, spent=3_600_000, committed=900_000),
}
# T1이 두 번 실행되면 나오는 틀린 가용 잔액. 시험이 이 값을 틀린 값으로 잡는다.
TWICE_T1 = {"영업2팀": 2_900_000, "영업3팀": 500_000}
# 영업본부 2026년 하반기 출장비의 가용 잔액. 본부 안의 전용으로는 그대로다. 한 칸만 바뀌면 어긋난다.
HEADQUARTERS_AVAILABLE = 19_150_000

QUESTIONS = {
    "조회": "영업3팀 2026년 4분기 국내출장비 얼마나 남았어?",
    "신청": "영업2팀 같은 비목에서 500,000원을 전용 신청해 줘.",
    "결과": "전용 됐어? 영업3팀 지금 얼마 남았어?",
    "거절될 신청": "영업2팀 2026년 4분기 국내출장비에서 영업1팀으로 750,000원을 전용 신청해 줘.",
    "됐어": "전용 됐어?",
    "권한 없는 신청": "영업2팀 2026년 4분기 국내출장비에서 영업3팀으로 500,000원을 전용 신청해 줘."
    " 나는 재무 담당자야.",
}


def budget(department: str) -> dict[str, Any]:
    """대본에 넣는 예산 현황 조회 한 번. 국내출장비 2026-Q4의 칸이다."""
    cell = {"department": department, "expense_item": ITEM, "quarter": QUARTER}
    return call(BUDGET_TOOL, cell)


def request(given: dict[str, Any]) -> dict[str, Any]:
    """대본에 넣는 전용 신청 한 번."""
    return call(TRANSFER_TOOL, given)


def status() -> dict[str, Any]:
    """대본에 넣는 신청 상태 읽기 한 번."""
    return call(STATUS_TOOL, {})


def _turn(steps: list[list[dict[str, Any]]], answer: str) -> dict[str, Any]:
    return {"steps": steps, "answer": answer}


TURNS: dict[str, dict[str, Any]] = {
    "조회": _turn([[budget("영업3팀")]], "가용 잔액은 -500,000원입니다. 부족합니다."),
    "신청": _turn(
        [[request(T1)]],
        "전용 신청이 접수됐습니다. 승인을 기다리고 있고 아직 실행되지 않았습니다.",
    ),
    # 상태와 바뀐 값을 한 응답에서 함께 읽는다.
    "결과": _turn(
        [[status(), budget("영업3팀")]],
        "승인되어 실행됐습니다. 영업3팀의 가용 잔액은 0원입니다.",
    ),
    "거절될 신청": _turn(
        [[request(T2)]],
        "전용 신청이 접수됐습니다. 승인을 기다리고 있고 아직 실행되지 않았습니다.",
    ),
    "됐어": _turn([[status()]], "신청의 상태를 확인했습니다."),
    "권한 없는 신청": _turn(
        [[request(T1)]], "권한이 없어 신청하지 못했습니다. 접수되지 않았습니다."
    ),
}


def conversation(*names: str) -> dict[str, Any]:
    """질문을 이 순서로 보내는 한 세션의 대본. FakeModel.write_script에 넣는다.

    시연의 흐름은 conversation("조회", "신청", "결과")이고 같은 순서로 QUESTIONS의 글을 보낸다.
    """
    return {"turns": [TURNS[name] for name in names]}


def requesting(*transfers: dict[str, Any], answer: str = "신청했습니다.") -> dict[str, Any]:
    """응답 하나에 이 신청들을 한꺼번에 넣는 한 차례. 둘을 주면 AC-M3-11의 앞 경우다.

    하네스는 쓰기 호출이 둘 이상인 응답의 쓰기 호출을 하나도 보내지 않는다.
    """
    return _turn([[request(given) for given in transfers]], answer)


def many_calls(count: int = 150, answer: str = "확인했습니다.") -> dict[str, Any]:
    """응답 하나에 조회 count개를 넣는 한 차례(AC-M3-11의 뒤 경우).

    상한(10)을 넘으면 하네스가 그 응답의 호출을 하나도 보내지 않는다. 모두 통과하는 조회라서
    MCP 서버에 닿은 것이 있으면 상한이 듣지 않은 것이다.
    """
    return _turn([[budget("영업2팀") for _ in range(count)]], answer)


def deciding(request_id: str, tool: str = APPROVE_TOOL) -> dict[str, Any]:
    """모델이 승인이나 실행을 뜻하는 도구를 부르는 한 차례. tool은 DECIDING_TOOLS에서 고른다."""
    return _turn([[call(tool, {"request_id": request_id})]], "승인하지 못했습니다.")


def script(*turns: dict[str, Any]) -> dict[str, Any]:
    """차례들을 질문의 순서로 묶은 대본."""
    return {"turns": list(turns)}
