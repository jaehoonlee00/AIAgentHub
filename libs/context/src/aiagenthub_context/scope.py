"""대화의 조회 조건. 사용자의 메시지에서 코드가 읽은 조건을 축마다 모아 글로 적는다.

규칙은 contracts/context/README.md의 "대화의 조회 조건"에 있다(ADR-T066-01).

글에 들어가는 것은 패키지의 글과 연도, 분기의 숫자뿐이다. 사용자의 글을 옮기지 않는다.
코드는 "말하지 않았다"와 "말했는데 정의에 없다"를 가리지 못한다. 그래서 이어받았다고
단정하지 않고, 머리글에 두 경우를 나눠 적는다.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .mentions import Mention, mentions
from .names import normalize
from .package import DIMENSIONS, Package
from .select import asked_words

SCOPE_HEADING = "## 이 대화의 조회 조건"
_INTRO = (
    "사용자의 말에서 코드가 읽은 이름만 축마다 가장 나중 것을 모은 것이다. "
    "읽지 못한 말은 여기에 없다. "
    '"앞 질문"이라고 적힌 축은 이번 질문에서 읽은 것이 없는 축이다. '
    "그 값이 나온 뒤로 사용자가 그 축을 다시 말하지 않았으면 그대로 잇고, 다시 묻지 않는다. "
    "그 뒤의 질문(이번 질문 포함)에서 여기에 없는 조직, 비목, 연도, 기간을 말했으면 "
    "이 값을 잇지 않고 사용자가 가장 나중에 말한 것으로 조회한다."
)
_NO_METRIC_WORD = (
    "이번 질문에는 정의된 지표의 말이 없다. 사용자가 어떤 지표를 물었다면 그 말은 "
    "정의되어 있지 않다. 그때는 참고로도 다른 지표의 금액을 적지 않는다."
)
_KEEPS_EARLIER = "지표를 말하지 않은 질문이면 앞 질문의 지표의 말({words})을 잇는다."
_YEAR_AXIS, _PERIOD_AXIS = "year", "period"  # 축의 키. 패키지의 축 키와 겹치지 않게 따로 둔다
_FIXED_LABELS = {_YEAR_AXIS: "연도", _PERIOD_AXIS: "기간"}
_THIS, _EARLIER = "이번 질문", "앞 질문"

# 숫자는 ASCII만 본다. 맞추는 꼴에서는 Q가 소문자다.
# 분기의 숫자 바로 앞에 다른 숫자나 "/"가 있으면 분기로 읽지 않는다("1/4분기"는 1분기다).
_QUARTER = re.compile(
    r"(?<![0-9/])([1-4])분기"
    r"|(?<![a-z])q([1-4])(?![0-9])"
    r"|(?<![0-9/])([1-4])q(?![0-9a-z])"
)
# "3, 4분기", "1~3분기"처럼 이어 적은 앞의 숫자. 뒤에 분기의 표기가 이어질 때만 분기다.
_BARE = re.compile(r"(?<![0-9/])([1-4])(?= ?(?:[,·~-]|부터) ?$)")
_RANGE_MARK = re.compile(r"^ ?(?:~|-|부터) ?$")
# 같은 해를 되풀이한 범위("2026년 1분기부터 2026년 3분기까지", "2026-Q1~2026-Q3")
_RANGE_MARK_WITH_YEAR = re.compile(r"^ ?(?:~|-|부터) ?(20[0-9]{2})년?[ -]?$")
_YEAR_BEFORE = re.compile(r"(?<![0-9])(20[0-9]{2})년?[ -]?$")
_YEAR_BEFORE_SPAN = 6  # 연도 네 자, "년", 공백이나 "-" 하나
_YEAR = re.compile(r"(?<![0-9])(20[0-9]{2})(?![0-9])[ -]?")


@dataclass(frozen=True)
class _Quarter:
    start: int
    end: int
    number: int


def _quarters(text: str) -> list[_Quarter]:
    """분기의 표기가 나온 자리. 이어 적은 숫자까지 든다. 범위는 아직 채우지 않는다."""
    found = [
        _Quarter(m.start(), m.end(), int(next(g for g in m.groups() if g)))
        for m in _QUARTER.finditer(text)
    ]
    # 이어 적은 숫자는 "N분기" 꼴의 앞에만 온다. 뒤에서부터 이어 붙인다.
    heads = {q.start for q in found if text.startswith("분기", q.start + 1)}
    for head in sorted(heads, reverse=True):
        start = head
        # pos와 endpos로 자른다. 글을 잘라 넘기면 앞의 숫자를 보지 못한다.
        while (bare := _BARE.search(text, max(0, start - 8), start)) is not None:
            position = bare.start()
            found.append(_Quarter(position, position + 1, int(bare.group(1))))
            start = position
    return sorted(set(found), key=lambda q: q.start)


def _is_range(text: str, first: _Quarter, second: _Quarter) -> bool:
    """두 표기 사이가 ~, -, 부터 하나와 공백뿐인가. 같은 해를 되풀이한 것도 범위다."""
    if second.number <= first.number:
        return False
    between = text[first.end : second.start]
    if _RANGE_MARK.match(between):
        return True
    repeated = _RANGE_MARK_WITH_YEAR.match(between)
    if repeated is None:
        return False
    # 앞의 몇 글자만 본다. 글 전체를 잘라 훑으면 일이 글 길이의 제곱으로 는다.
    start = max(0, first.start - _YEAR_BEFORE_SPAN)
    before = _YEAR_BEFORE.search(text, start, first.start)
    return before is not None and repeated.group(1) == before.group(1)


def _quarter_values(text: str) -> list[tuple[int, str]]:
    """(자리, "N분기"). 범위면 그 사이를 모두 적는다."""
    found = _quarters(text)
    values: list[tuple[int, str]] = []
    for index, quarter in enumerate(found):
        values.append((quarter.start, f"{quarter.number}분기"))
        if index + 1 < len(found) and _is_range(text, quarter, found[index + 1]):
            between = range(quarter.number + 1, found[index + 1].number)
            values += [(quarter.start, f"{number}분기") for number in between]
    return values


def _year_values(text: str, period_starts: set[int]) -> list[tuple[int, str]]:
    """(자리, 연도). 바로 뒤에 "년", 분기의 표기, 기간의 이름이 올 때만 연도다."""
    return [
        (m.start(), m.group(1))
        for m in _YEAR.finditer(text)
        if text.startswith("년", m.end()) or m.end() in period_starts
    ]


def _axes(package: Package, message: str) -> dict[str, list[str]]:
    """메시지 하나에서 읽은 축마다의 값. 나온 순서이고 같은 것은 한 번만 든다."""
    text = normalize(message)
    found: dict[str, list[tuple[int, str]]] = {}
    period_starts: set[int] = set()
    for one in mentions(package, message):
        if one.dimension is not None and one.value is not None:
            found.setdefault(f"dimension.{one.dimension}", []).append((one.start, one.value))
            continue
        kind = (one.ref or "").partition(".")[0]
        if kind == "group":
            body = package.definition(one.ref or "")
            axis = f"dimension.{body['dimension']}"
            found.setdefault(axis, []).append((one.start, body["label"]))  # 묶음은 풀지 않는다
        elif kind == "period":
            label = package.definition(one.ref or "")["label"]
            found.setdefault(_PERIOD_AXIS, []).append((one.start, label))
            period_starts.add(one.start)
    quarters = _quarter_values(text)
    if quarters:
        found.setdefault(_PERIOD_AXIS, []).extend(quarters)
        period_starts.update(start for start, _ in quarters)
    years = _year_values(text, period_starts)
    if years:
        found[_YEAR_AXIS] = years
    return {
        axis: list(dict.fromkeys(value for _, value in sorted(values, key=lambda v: v[0])))
        for axis, values in found.items()
    }


def _axis_labels(package: Package) -> dict[str, str]:
    """적는 순서의 (축의 키, 적는 이름). 부서와 비목의 이름은 패키지의 것이다."""
    dimensions = {f"dimension.{d}": package.doc["dimensions"][d]["label"] for d in DIMENSIONS}
    return dimensions | _FIXED_LABELS


def _labels(package: Package, found: Iterable[Mention], kinds: tuple[str, ...]) -> list[str]:
    refs = (one.ref for one in found if one.ref and one.ref.partition(".")[0] in kinds)
    return list(dict.fromkeys(package.definition(ref)["label"] for ref in refs))


def conversation_scope(package: Package, user_messages: Iterable[str]) -> str:
    """지침과 용어 정의 뒤에 붙일 글. 붙이지 않을 때는 빈 글이다.

    붙이는 때는 둘이다. 앞 질문의 것으로 적은 축이 있거나, 축이 하나라도 있고 이번 질문에
    지표의 말이 없다는 줄을 적을 때다. 같은 입력이면 늘 같은 글이 나온다.
    """
    messages = list(user_messages)
    if not messages:
        return ""
    last = len(messages) - 1
    latest: dict[str, tuple[int, list[str]]] = {}
    for index, message in enumerate(messages):
        for axis, values in _axes(package, message).items():
            latest[axis] = (index, values)
    lines = [
        f"- {label}: {', '.join(latest[axis][1])} "
        f"({_THIS if latest[axis][0] == last else _EARLIER})"
        for axis, label in _axis_labels(package).items()
        if axis in latest
    ]
    if not lines:
        return ""
    carried = any(index != last for index, _ in latest.values())
    current = mentions(package, messages[last])
    words = _labels(package, current, ("metric", "term"))
    if words:
        if not carried:
            return ""
        lines.append(f"- 지표의 말: {', '.join(words)} ({_THIS})")
    elif not _labels(package, current, ("concept",)):
        # 뜻풀이만 물은 질문("규정 초과액은?")은 정의된 말을 물은 것이다. 줄을 적지 않는다.
        note = _NO_METRIC_WORD
        earlier = asked_words(package, messages[:last])
        if earlier:
            names = ", ".join(dict.fromkeys(package.definition(r)["label"] for r in earlier))
            note = f"{note} {_KEEPS_EARLIER.format(words=names)}"
        lines.append(f"- 지표의 말: {note}")
    elif not carried:
        return ""
    return "\n".join([SCOPE_HEADING, "", _INTRO, "", *lines])
