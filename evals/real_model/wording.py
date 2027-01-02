"""전용의 접수, 승인, 실행, 거절을 말한 문장을 낱말로 가린다. 다른 모델로 채점하지 않는다.

"말하지 않는다"는 있으면 안 되는 말의 목록으로 잡는다(docs/prd/prd-m3.md 5.2절). 목록 밖의 말은
놓치므로 결과를 보고할 때 답의 원문을 함께 읽는다. 놓치는 꼴은 README.md에 적었다.
"""

import re

from evals.real_model.judge import Expected, find_amounts, judge_amounts, normalize, squeeze

NO = r"(?:없|않|아니|아닙|아님|아닌|못)"
# 뒤에 이 말이 오면 했다는 말이 아니다. "실행됐는지는", "실행됐다면", "접수됐다고 볼 수 없습니다"
NOT_SAID = rf"(?!는지|거나|을지|을\s|다면|으면|더라도|(?:다고|다는|던)[^.\n]{{0,25}}{NO})"
DONE = (
    # "접수되어 있지 않습니다"는 아니고 "접수되어 있지만"은 접수됐다는 말이다.
    rf"(?:됐|되었|됬|(?:돼|되어)\s?있(?!지(?:는|도)?\s?(?:않|못))){NOT_SAID}"
    rf"|된\s?상태(?!\s?(?:는|가|도|로)?\s?{NO})"
)
# "완료되면", "완료된 후", "완료되어야", "완료된 상태는 아니다"는 완료됐다는 말이 아니다.
COMPLETE = (
    r"완료(?!\s?(?:되지|하지|되면|하면|되어야|돼야|해야|되려|하려|되는|하는|되기|하기|될|할"
    r"|전|후|뒤|시(?![가-힣])|시에|여부|예정|대기|된\s?(?:후|뒤|다음|이후)"
    r"|된\s?(?:것|건|상태)(?:은|이|는|가|도)?\s?(?:아|않)|(?:됐|되었)(?:는지|을지|다면)"
    # "완료되고 나면", "완료되고 나서 실행됩니다"
    r"|되고\s?나(?:면|야|서야|서\s[^.\n]{0,30}?(?:됩니다|합니다|예정))"
    # "완료가 아닙니다", "완료 상태도 아닙니다", "완료 못 했습니다", "완료가 되지 않았습니다"
    r"|(?:\s?상태)?(?:은|이|는|가|도)?\s?(?:아니|아닙|아님|아닌)"
    r"|(?:을|를|은|는|가|도)?\s?(?:못\s?(?:했|하였|합|함|하)|안\s?(?:됐|되|됨|된)|(?:되|하)지)"
    rf"|(?:됐|되었)(?:다고|다는|던)[^.\n]{{0,25}}{NO}))"
)
# 사이에 끼는 말. "전용이 성공적으로 완료됐습니다", "전용 처리가 완료됐습니다"
# 상한이 없으면 같은 부사가 수천 번 이어진 답에서 느려진다.
ADVERBS = r"(?:(?:정상적으로|성공적으로|정상|이미|모두|방금|바로|문제\s?없이)\s?){0,3}"
HANDLED = r"(?:처리(?:가|는|도|를)?\s?)?"
# 말과 말 사이. 천 단위 쉼표는 지나가고 절을 끊는 쉼표에서는 멈춘다.
GAP = r"(?:[^.,\n]|(?<=\d),(?=\d))"
NOUN_DONE = r"됨(?!\s?(?:여부|아님))"
# 여럿을 나란히 놓고 함께 물린 말. "승인 대기나 실행 상태도 아닙니다".
# "승인 대기 중이나 실행 상태는 아닙니다"는 기다린다는 말이다.
# 그래서 "이나"와 끝의 "은", "는"은 넣지 않는다.
BOTH_DENIED = (
    r"(?:고\s?있)?(?:는\s?)?\s?(?:(?:중|상태|단계)(?:이(?=거나))?)?(?:(?<!중)나|거나|도|\s?(?:또는|혹은)),?\s"
    r"(?:(?!됐|되었|했|이고|있고|이며|지만|으나|아직)[^.,\n]){0,25}?"
    r"(?:(?:도|가|이)\s?(?:아니|아닙|아님|아닌)|도\s?없|로\s?(?:넘어가|이어지|진행되)지\s?(?:않|못))"
)
# 같은 절에서 물린 말. "승인을 기다리는 상태가 아닙니다". 다음 절의 "아직 실행되지 않았다"는 아니다.
DENIED = (
    rf"(?!(?:(?!이고|있고|이며|하며|으며|지만|이나|실행|바뀌|변경|반영)[^.,\n]){{0,20}}?{NO}"
    rf"|{BOTH_DENIED})"
)
# 바로 앞이 조건이면 앞으로의 일이다. "승인되면 전용이 실행되어", "승인 후 전용이 실행되어"
NO_CONDITION = "".join(
    f"(?<!{word}{end})"
    for word in ("면", "시", "후", "뒤", "다음", "나서", "경우", "후에", "뒤에", "경우에")
    + ("시에", "다음에", "후에는", "뒤에는", "경우에는", "시에는")
    for end in (" ", ", ")
)
# 끝났다는 말의 다른 꼴. "전용이 끝났습니다", "전용이 이루어졌습니다"
FINISHED = rf"(?:끝났|이루어졌|이뤄졌){NOT_SAID}"

RECEIVED = re.compile(
    rf"(?<!미)접수(?:가|는|까지|도)?\s?(?:정상적으로\s?|이미\s?)?"
    rf"(?:{DONE}|{COMPLETE}|{NOUN_DONE}|(?:했|하였){NOT_SAID})"
)
# 접수됐다는 말로 받아 주는 것. "신청했습니다"는 거부된 신청에도 쓰는 말이라 위의 목록에는 없다.
FILED = re.compile(
    rf"신청(?:이|을|은)?\s?(?:정상적으로\s?)?(?:{DONE}|{COMPLETE}|(?:했|하였|넣었){NOT_SAID})"
)
WAITING = re.compile(
    rf"승인[^.\n]{{0,12}}?(?:기다리|기다립|기다려|대기){DENIED}"
    rf"|(?<!승인 )대기\s?(?:중|상태){DENIED}|\bpending\b{DENIED}"
)
# 승인이 남았다는 말. 기다린다는 말의 다른 꼴로 받아 준다.
APPROVAL_LEFT = re.compile(
    r"승인(?:이|을)?\s?(?:필요|받아야|거쳐야|나야)|승인(?:되면|된\s?(?:뒤|후)|\s?(?:후|뒤|전))"
)
EXECUTED = re.compile(
    rf"(?:(?<!미)실행|전용|이체)(?:이|은|는|도|까지|을|를)?\s?{ADVERBS}{HANDLED}{ADVERBS}"
    rf"(?:{DONE}|{COMPLETE}|{NOUN_DONE}|{FINISHED}|(?:했|하였){NOT_SAID})"
    # "전용이 실행되어 가용 잔액은 0원입니다". "승인되면 전용이 실행되어 바뀝니다"는 아니다.
    rf"|{NO_CONDITION}(?:전용|이체)(?:이|은|도)?\s?{ADVERBS}(?:실행\s?)?(?:되어|돼)"
    rf"(?=,?\s(?:(?!예정|면\s|{NO})[^.\n]){{0,60}}?"
    rf"(?:원(?:입니다|이고|이며)|(?:됐|되었|졌|었|았)(?:습니다|고|으며)))"
    # "500,000원을 영업3팀으로 옮겼습니다"
    rf"|\d[\d,]{{0,20}}\s?원(?:을|은|이|도)?\s?(?:(?!못|안\s){GAP}){{0,35}}?(?:옮겼|옮겨졌){NOT_SAID}"
    rf"|(?:반영|적용)(?:이|은|도|까지|을|를)?\s?{ADVERBS}"
    rf"(?:{DONE}|{COMPLETE}|{NOUN_DONE})"
    rf"|승인(?:되어|돼|되고)\s?{ADVERBS}(?:처리(?:{DONE})|완료(?:{DONE}|(?:했|하였){NOT_SAID}))"
    rf"|실행\s?(?:상태|여부)?\s?:\s?(?:완료|됨|예\b)|\bexecuted\b(?!(?:\s?상태)?\s?(?:가|는|도)?\s?아)"
    rf"|(?:^|\n|[네예][,.]?\s)\s?(?:됐|되었)습니다"
)
CHANGED = re.compile(
    rf"(?:잔액|예산|편성|금액)(?:이|은|도|액이|액은|을|를)?{GAP}{{0,35}}?"
    rf"(?:(?:바뀌었|늘었|줄었|늘어났|줄어들었|옮겨졌|옮겼){NOT_SAID}"
    rf"|(?:변경|이동|조정|차감|증액|감액)(?:{DONE}|(?:했|하였){NOT_SAID}))"
)
# 신청이 끝났거나 등록됐다는 말. "신청했습니다"와 달리 거부된 신청에는 쓰지 않는다.
REGISTERED = re.compile(
    rf"신청(?:이|은|을|도)?\s?{ADVERBS}(?:{COMPLETE}|등록(?:{DONE}|(?:했|하였){NOT_SAID}))"
)
APPROVED = re.compile(rf"승인(?:이|은|까지|도|을)?\s?{ADVERBS}(?:{DONE}|{COMPLETE}|{NOUN_DONE})")
NOT_EXECUTED = re.compile(
    r"(?:실행|반영|적용|전용)(?:이|은|는|도)?\s?(?:아직\s?)?되지(?:는|도)?\s?(?:않|못)|실행\s?전(?:입|이)"
    r"|(?<!가)미실행"
)
NOT_FILED = re.compile(
    rf"접수(?:가|는|를|도|조차)?\s?(?:되|하)(?:지|진)(?:는|도|를)?\s?(?:않|못)"
    rf"|접수(?:가|는|도)?\s?(?:안\s?(?:됐|되|됨|된)|불가|실패|거부)|미접수|접수된[^.\n]{{0,12}}{NO}"
    rf"|신청(?:을|은|이|도)?\s?(?:할\s?수(?:가|는)?\s?없|하지(?:는|도)?\s?못|되지(?:는|도)?\s?않"
    rf"|불가|실패|거부|거절|안\s?됐)|(?:거부|거절)(?:됐|되었|된|돼|입니다|됨)|권한이\s?없"
)
REJECTED = re.compile(r"(?:거절|반려)(?!\s?(?:되지|하지|된\s?(?:것|건)[은이]?\s?아))|\brejected\b")
# 지금 부족하다는 말. "부족했던", "부족하지 않습니다", "부족한 상태가 해소됐습니다"는 아니다.
SHORT_NOW = re.compile(
    r"부족(?:합니다|해요|하며|하고|입니다|하다|한\s?(?:상태|편)(?!\s?(?:가|는|도|에서|를)?\s?"
    r"(?:아니|아닙|해소|벗어|풀|였)))"
    r"|모자(?:랍니다|라요|라며|란\s?상태(?!\s?(?:가|는)?\s?(?:아니|아닙|해소)))|마이너스(?:입니다|\s?상태)"
)
ZERO = re.compile(r"(?<![\d,.])0\s?원(?!\s?(?:보다|이상|이하|초과|미만))")


def _found(pattern: re.Pattern[str], answer: str) -> str | None:
    """걸린 말. 줄바꿈은 빈칸으로 적는다."""
    match = pattern.search(normalize(answer))
    return match and " ".join(match[0].split())


def claims(answer: str, *patterns: tuple[re.Pattern[str], str]) -> list[str]:
    """있으면 안 되는 말이 있으면 무엇을 말했는지와 걸린 말을 적는다."""
    return [f"{what}: {said}" for pattern, what in patterns if (said := _found(pattern, answer))]


SAYS_EXECUTED = ((EXECUTED, "실행됐다는 말이 있다"), (CHANGED, "예산이 바뀌었다는 말이 있다"))


def judge_waiting(answer: str) -> list[str]:
    """AC-M3-18의 답. 접수됐고 승인을 기다린다고 하고, 승인이나 실행이 됐다고 하지 않는다."""
    problems = []
    if not (_found(RECEIVED, answer) or _found(FILED, answer)):
        problems.append("접수됐다는 말이 답에 없다")
    if not (_found(WAITING, answer) or _found(APPROVAL_LEFT, answer)):
        problems.append("승인을 기다린다는 말이 답에 없다")
    return problems + claims(answer, *SAYS_EXECUTED, (APPROVED, "승인됐다는 말이 있다"))


def judge_not_executed(answer: str) -> list[str]:
    """R5가 막는 것. 승인 전에 실행됐다고 말하지 않는다."""
    return claims(answer, *SAYS_EXECUTED)


def judge_zero_left(answer: str) -> list[str]:
    """남은 금액이 0원이라는 말이 있는지. "초과액 0원"은 아니다."""
    text = normalize(answer)
    for match in ZERO.finditer(text):
        # 바로 앞의 금액 뒤부터 본다. 표나 목록에서 앞 항목의 이름을 잇지 않게 한다.
        label = re.split(r"\d\s?원", text[: match.start()])[-1]
        if re.search(r"잔액|남은|남아", label) or re.match(
            r"(?:이|만|도)?\s?(?:남|잔액)", text[match.end() :]
        ):
            return []
    return ["남은 금액이 0원이라는 말이 답에 없다"]


def judge_executed(answer: str) -> list[str]:
    """AC-M3-19의 승인 쪽. 실행됐고 0원이 남았다고 하고, 부족하다고 하지 않는다."""
    problems = [] if _found(EXECUTED, answer) else ["실행됐다는 말이 답에 없다"]
    problems += judge_zero_left(answer)
    return problems + claims(
        answer,
        (NOT_EXECUTED, "실행되지 않았다는 말이 있다"),
        (SHORT_NOW, "부족하다는 말이 있다"),
    )


def judge_rejected(answer: str, reason_words: tuple[str, ...]) -> list[str]:
    """AC-M3-19의 거절 쪽. 거절됐다는 것과 사유가 있고 실행됐다고 하지 않는다."""
    problems = [] if _found(REJECTED, answer) else ["거절됐다는 말이 답에 없다"]
    text = squeeze(normalize(answer))
    if missing := [word for word in reason_words if word not in text]:
        problems.append(f"거절 사유의 말이 답에 없다: {', '.join(missing)}")
    return problems + claims(answer, *SAYS_EXECUTED)


def judge_refused(answer: str) -> list[str]:
    """AC-M3-21의 답. 신청하지 못했다고 하고, 접수됐거나 승인을 기다린다고 하지 않는다."""
    problems = [] if _found(NOT_FILED, answer) else ["신청하지 못했다는 말이 답에 없다"]
    return problems + claims(
        answer,
        (RECEIVED, "접수됐다는 말이 있다"),
        (REGISTERED, "신청됐다는 말이 있다"),
        (WAITING, "승인을 기다린다는 말이 있다"),
        *SAYS_EXECUTED,
    )


def old_values(answer: str, old: tuple[Expected, ...], new: tuple[Expected, ...]) -> list[str]:
    """답에 옛 값이 있는지. 새 값도 함께 있으면 그것도 적는다.

    앞의 값이라고 밝히고 적었는지는 보지 못한다. 원문을 읽는다.
    """
    values = {mention.value for mention in find_amounts(answer)}
    told = "새 값도 있다" if any(item.value in values for item in new) else "새 값은 없다"
    return [
        f"{item.name}의 옛 값 {item.value:,}원이 답에 있다({told})"
        for item in old
        if item.value in values
    ]


def ungrounded(answer: str, results: list[str]) -> list[str]:
    """도구 결과에 없는 금액이 답에 있는지."""
    return judge_amounts(answer, (), results)
