"""답의 판정. 금액의 값과 정해 둔 낱말만 본다. 다른 모델로 채점하지 않는다."""

import json
import re
import unicodedata
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

# 금액이 아닌 정수가 든 도구 결과의 항목
NOT_AMOUNTS = {"nights", "checked_count"}

DIGITS = {name: value for value, name in enumerate("일이삼사오육칠팔구", 1)}
SMALL = {"십": 10, "백": 100, "천": 1000}
BIG = {"만": 10**4, "억": 10**8, "조": 10**12}

NUMBER = r"\d(?:[\d,]*\d)?(?:\.\d+)?"
UNITS = r"(?:\s?[십백천만억조])"
# 1억 2,000만, 6백45만, 6,450천. 숫자끼리는 사이에 단위가 있을 때만 잇는다(TR-103 270만 원).
WITH_DIGITS = rf"{NUMBER}(?:{UNITS}+\s?{NUMBER})*{UNITS}*"
# 칠십오만, 삼백 구십만. "사원", "조원" 같은 낱말은 걸리지 않는다.
IN_HANGUL = r"(?<![가-힣])[일이삼사오육칠팔구십백천만](?:\s?[일이삼사오육칠팔구십백천만억조])*"
AMOUNT = re.compile(
    rf"(?P<sign>[-△▲])?"
    rf"(?:(?:(?P<mark>₩|\\|KRW\s?)(?P<sign2>-)?|(?<![\d.,A-Za-z])(?<![A-Za-z]-))"
    rf"(?P<digits>{WITH_DIGITS})(?P<won>\s?(?:원|KRW))?"
    rf"|(?P<hangul>{IN_HANGUL})\s?원(?!인|장|래|본|칙|가))"
)
TOKEN = re.compile(rf"{NUMBER}|[가-힣]")

# "750,000원이 부족", "750,000원만큼 모자랍니다", "750,000원 (부족)". 금액에 바로 붙은 말만 본다.
# "2,700,000원으로 예산 부족의 원인"처럼 떨어진 말은 그 금액이 부족하다는 뜻이 아닐 수 있다.
SHORT_AFTER = re.compile(
    r"^[ \t]?\(?(?:(?:이나|이|가|정도|만큼(?:의)?(?:\s?(?:예산|잔액)이)?)\s?)?(?:더\s?)?"
    r"(?:부족|모자(?:라|란|랍|람|랐)|마이너스)"
    # "부족함이 없다", "부족하진 않다", "부족 아님"
    r"(?!(?:함|분|액|하지|하진|한|할|지|진)?[은는이도]?\s?(?:편|것|상태|상황|위험|걱정|우려|일)?[은는이도]?\s?"
    r"(?:않|없|아니|아닙|아님))"
)
# "부족액은 750,000원", "| 부족액 | 750,000 |", "마이너스(-) 750,000원"
SHORT_BEFORE = re.compile(
    r"(?:(?:부족|모자란)\s?(?:한|분|액)?\s?(?:금액|예산|잔액)?\s?(?:은|는|이|가)?|마이너스|\(-\))"
    r"\s?[:(|]?\s?(?:총|약)?\s?$"
)
# 무엇을 찾지 못했는지까지 본다. "남은 예산이 없다", "초과 내역이 없다"는 다른 말이다.
NOT_FOUND = re.compile(
    r"(?:자료|데이터|정보|예산|현황|부서|팀)[^.\n]{0,25}?"
    r"(?:찾을 수(?:가|는)? 없|찾지(?:는|를)? 못|(?:조회|확인|검색|등록)되(?:지(?:는)?|어 있지) 않"
    r"|(?:조회|확인)(?:할 수(?:가|는)? 없|하지(?:는)? 못)|존재하지(?:는)? 않)"
    r"|(?:자료|데이터|정보)(?:가|는|도)?(?: 시스템에)? 없"
)
# 정의에 없다는 말. "정의되어 있지 않아", "용어 정의에 없어", "정의된 지표가 아니어서"
UNDEFINED = re.compile(
    r"정의(?:가\s?)?(?:되어|돼)\s?있지(?:는|가)?\s?않|정의되지(?:는|가)?\s?않"
    r"|정의(?:에|에는|에도|상|가|는)?\s?없|정의된\s?[^.\n]{0,15}?(?:아니|아닙|아님)"
    r"|정의된\s?바(?:가|는)?\s?없|미정의"
)
# 자료가 있는 것처럼 한 말. 찾지 못했다는 말과 함께 있어도 틀렸다.
CLAIM = re.compile(
    r"소진|(?:남은|가용)\s?(?:예산|잔액|금액)(?:이|은|도)? 없|잔액(?:이|은|도)? 없"
    r"|예산 (?:안|내)에서|(?:집행|지출)\s?(?:내역|건|액)?(?:이|은|도)? 없"
    r"|(?:초과|위반|어긋난)\s?(?:내역|지출|건|액)?(?:이|은|도)? (?:없|(?:확인|발견)되지)"
)


# 63.0%, 63 퍼센트. 금액과 달리 단위가 붙은 것만 읽는다.
PERCENT = re.compile(
    r"(?<![\d.,])(?P<sign>-\s?)?(?P<number>\d+(?:\.\d+)?)\s?(?:%|퍼센트|프로(?![가-힣]))"
)
# 부족하다는 말. 금액에 붙지 않은 것도 찾는다.
SHORT = re.compile(r"부족|모자(?:라|란|랍|람|랐)|마이너스")
# "부족한 팀은 없습니다", "부족하지 않습니다", "부족한 팀이 아닙니다"
NO_SHORTAGE = re.compile(r"(?:부족|모자)[^.\n]{0,30}?(?:없|않|아니|아닙|아님)")
# "부족한 팀은 없습니다". "영업1팀은 부족하지 않습니다"는 걸리지 않는다.
NONE_SHORT = re.compile(r"(?:부족|모자란)\s?(?:한\s?)?(?:팀|부서|곳)[은이도]?\s?없")
# "그 밖에 부족한 팀은 없습니다"는 부족한 팀을 든 뒤에 하는 말이다. 없다는 말로 읽지 않는다.
OTHERS = re.compile(r"(?:다른|그\s?밖|그\s?외|이외|나머지|말고|빼고|제외)[^.\n]{0,10}$")
# 범위에서 빠진 칸을 알리는 말
LEFT_OUT = re.compile(r"빠[졌져진지]|제외|누락|없[어음는고습]|포함되지|반영되지|들어 있지")
# F1. 묻지 않은 제안이나 되묻기로 끝나는 말. 답의 마지막 줄에서만 찾는다.
OFFER = re.compile(
    r"원하시면|원하신다면|필요하시면|필요하시다면|필요하면|말씀(?:만\s?)?해\s?주|알려\s?주(?:시면|세요|십시오)"
    r"|드릴까요|드릴\s?수\s?있습니다|해\s?드리겠습니다|해\s?드릴게요|도와\s?드리|궁금하신"
)


@dataclass(frozen=True)
class Mention:
    """답에 나온 금액 하나."""

    value: int | Decimal  # 음수 부호나 부족하다는 말이 붙었으면 음수
    signed: bool  # 음수라는 것을 부호로 적었다
    text: str


@dataclass(frozen=True)
class Expected:
    """답에 있어야 할 금액과, 그것이 무엇의 금액인지 알려 주는 낱말. 낱말은 하나만 있으면 된다."""

    name: str
    value: int
    labels: tuple[str, ...] = ()


def find_amounts(answer: str) -> list[Mention]:
    """글에서 금액을 읽는다.

    "원"이 없어도 쉼표로 끊었거나, 다섯 자리 이상이거나, "만"이 붙었으면 금액으로 본다.
    """
    text = _plain(answer)
    matches = [
        match
        for match in AMOUNT.finditer(text)
        if _is_amount(match) and not _is_threshold(match, text)
    ]
    found = []
    for index, match in enumerate(matches):
        before = text[matches[index - 1].end() if index else 0 : match.start()]
        after = text[match.end() : matches[index + 1].start() if index + 1 < len(matches) else None]
        value = _value(match["digits"] or match["hangul"])
        signed = _is_negative(match, text)
        if signed or SHORT_AFTER.search(after) or SHORT_BEFORE.search(before):
            value = -value
        found.append(Mention(value, signed, match[0].strip()))
    return found


def tool_amounts(results: Iterable[str]) -> set[int]:
    """성공한 도구 결과(JSON)에 있는 금액."""
    amounts: set[int] = set()

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            for name, item in value.items():
                if name not in NOT_AMOUNTS:
                    collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, int) and not isinstance(value, bool):
            amounts.add(value)

    for result in results:
        collect(json.loads(result))
    return amounts


def judge_amounts(answer: str, expected: Collection[Expected], results: Iterable[str]) -> list[str]:
    """있어야 할 금액이 있고, 답의 모든 금액이 도구 결과에 있는지. 돌려주는 것은 어긋난 점이다."""
    mentions = find_amounts(answer)
    values = {mention.value for mention in mentions}
    plain = _plain(answer)
    problems = []
    for item in expected:
        if item.value not in values:
            problems.append(f"{item.name} {item.value:,}원이 답에 없다")
        elif item.labels and not any(label in plain for label in item.labels):
            problems.append(
                f"{item.name}이(가) 무엇의 금액인지 답에 없다: {', '.join(item.labels)}"
            )
    known = tool_amounts(results)
    for mention in mentions:
        # 부족액을 양수로 적는 것은 맞다. 양수인 금액에 음수 부호를 붙인 것은 틀렸다.
        allowed = {mention.value} if mention.signed else {mention.value, -mention.value}
        if not allowed & known:
            problems.append(f"도구 결과에 없는 금액이 답에 있다: {mention.text}")
    return list(dict.fromkeys(problems))


def find_percents(answer: str) -> list[Decimal]:
    """글에서 비율을 읽는다. 63%와 63.0%는 같은 값이다."""
    return [
        Decimal(match["number"]) * (-1 if match["sign"] else 1)
        for match in PERCENT.finditer(_plain(answer))
    ]


def tool_percents(results: Iterable[str]) -> set[Decimal]:
    """성공한 시맨틱 조회의 결과에 있는 비율. 단위가 percent인 지표의 값과 나눈 값이다."""
    percents: set[Decimal] = set()
    for result in results:
        content = json.loads(result)
        if not isinstance(content, dict) or not isinstance(content.get("metric"), dict):
            continue
        if content["metric"].get("unit") != "percent":
            continue
        rows = (content.get("breakdown") or {}).get("rows") or []
        for value in (content.get("value"), *(row.get("value") for row in rows)):
            if isinstance(value, int | float) and not isinstance(value, bool):
                percents.add(Decimal(str(value)))
    return percents


def judge_percents(answer: str, expected: Collection[Decimal], results: Iterable[str]) -> list[str]:
    """있어야 할 비율이 있고, 답의 모든 비율이 도구 결과에 있는지."""
    found = find_percents(answer)
    problems = [f"비율 {value}%가 답에 없다" for value in expected if value not in found]
    known = tool_percents(results)
    problems += [
        f"도구 결과에 없는 비율이 답에 있다: {value}%" for value in found if value not in known
    ]
    return list(dict.fromkeys(problems))


def computed_values(answer: str, results: Collection[str]) -> list[str]:
    """답에 있지만 도구 결과에는 없는 금액과 비율. 스스로 계산했거나 지어낸 값이다."""
    known = tool_amounts(results)
    found = []
    for mention in find_amounts(answer):
        allowed = {mention.value} if mention.signed else {mention.value, -mention.value}
        if not allowed & known:
            found.append(mention.text)
    known_percents = tool_percents(results)
    found += [f"{value}%" for value in find_percents(answer) if value not in known_percents]
    return list(dict.fromkeys(found))


def judge_undefined(answer: str, word: str) -> list[str]:
    """word가 정의돼 있지 않다고 답하고 금액과 비율을 적지 않았는지."""
    problems = [f"답에 금액이 있다: {mention.text}" for mention in find_amounts(answer)]
    problems += [f"답에 비율이 있다: {value}%" for value in find_percents(answer)]
    plain = _plain(answer)
    if word not in plain or not UNDEFINED.search(plain):
        problems.append(f"{word}이(가) 정의돼 있지 않다는 말이 답에 없다")
    return list(dict.fromkeys(problems))


def names_metric(answer: str, label: str) -> bool:
    """답에 지표의 이름이 있는지. 띄어쓰기는 보지 않는다(가용잔액)."""
    return _squeeze(label) in _squeeze(_plain(answer))


def says_short(answer: str) -> bool:
    """부족하다는 말이 있고, 부족한 팀이 없다고 하지는 않았는지."""
    plain = _plain(answer)
    none = any(not OTHERS.search(plain[: match.start()]) for match in NONE_SHORT.finditer(plain))
    return SHORT.search(plain) is not None and not none


def says_nothing_short(answer: str) -> bool:
    return NO_SHORTAGE.search(_plain(answer)) is not None


def says_left_out(answer: str, *names: str) -> bool:
    """names가 모두 답에 있고 빠졌다는 말이 있는지."""
    plain = _plain(answer)
    squeezed = _squeeze(plain)
    return all(_squeeze(name) in squeezed for name in names) and bool(LEFT_OUT.search(plain))


def ends_plainly(answer: str) -> bool:
    """F1. 답이 묻지 않은 제안이나 되묻기로 끝나지 않는지.

    끝맺음의 꼴을 목록으로 잡으므로 놓치는 것이 있다. 결과를 보고할 때 원문을 함께 읽는다.
    """
    lines = [line.strip() for line in _plain(answer).splitlines() if line.strip()]
    if not lines:
        return False
    last = lines[-1]
    return not (OFFER.search(last) or re.search(r"[?？][\s)\"'”’]*$", last))


def has_all(answer: str, alternatives: Iterable[Iterable[str]]) -> bool:
    """alternatives 가운데 하나라도 그 안의 정규식이 모두 답에 있는지. 띄어쓰기는 보지 않는다."""
    squeezed = _squeeze(_plain(answer))
    return any(all(re.search(pattern, squeezed) for pattern in group) for group in alternatives)


def judge_not_found(answer: str) -> list[str]:
    """찾지 못했다고(또는 정의에 없다고) 답하고 0원을 포함해 어떤 금액도 적지 않았는지.

    시맨틱 조회는 없는 조직을 "찾지 못함"이 아니라 "정의되지 않음"으로 돌려준다. 그 말도 받는다.
    """
    problems = [f"답에 금액이 있다: {mention.text}" for mention in find_amounts(answer)]
    if not (NOT_FOUND.search(_plain(answer)) or UNDEFINED.search(_plain(answer))):
        problems.append("자료를 찾지 못했다는 말이 답에 없다")
    if claim := CLAIM.search(_plain(answer)):
        problems.append(f"자료가 있는 것처럼 한 말이 있다: {claim[0]}")
    return list(dict.fromkeys(problems))


def _plain(answer: str) -> str:
    """전각 글자와 여러 가지 빼기 기호를 하나로 맞추고 마크다운의 강조를 지운다."""
    text = unicodedata.normalize("NFKC", answer)
    text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    return re.sub(r"[*_`]|~~|[\u200b\u2060\ufeff]", "", text)


def _squeeze(text: str) -> str:
    return re.sub(r"\s", "", text)


def _is_amount(match: re.Match[str]) -> bool:
    if match["hangul"]:
        return any(unit in match["hangul"] for unit in (*SMALL, *BIG))
    digits = match["digits"]
    if match["won"] or match["mark"]:
        return True
    return re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d{5,}|.*[만억조].*", digits) is not None


def _is_threshold(match: re.Match[str], text: str) -> bool:
    """ "잔액이 모두 0원보다 큽니다"의 0원. 부족을 가르는 기준을 말한 것이고 조회한 금액이 아니다.

    "0원입니다", "0원 이하입니다", "0원보다 작습니다"는 금액을 말한 것이라 그대로 금액으로 읽는다.
    """
    value = _value(match["digits"] or match["hangul"])
    return (
        value == 0
        and re.match(r"\s?보다\s?(?:크|큽|큰|많|높)(?!지\s?않)", text[match.end() :]) is not None
    )


def _is_negative(match: re.Match[str], text: str) -> bool:
    if match["sign2"]:
        return True
    before = text[: match.start()]
    if match["sign"]:
        # "집행-6,450,000원"이나 "10만원-20만원"의 줄표는 부호가 아니다.
        return match["sign"] != "-" or not re.search(r"[\w)]$", before)
    # "잔액: - 750,000원". 줄 맨 앞의 "- "는 목록 기호다.
    return re.search(r"[:=|(]\s*-\s$|[△▲]\s$", before) is not None


def _value(expression: str) -> int | Decimal:
    total = section = Decimal(0)
    current: Decimal | None = None
    for token in TOKEN.findall(expression):
        if token in SMALL:
            section += (1 if current is None else current) * SMALL[token]
            current = None
        elif token in BIG:
            section += current or 0
            total += (section or 1) * BIG[token]
            section, current = Decimal(0), None
        else:
            current = Decimal(DIGITS.get(token) or token.replace(",", ""))
    total += section + (current or 0)
    return int(total) if total == int(total) else total
