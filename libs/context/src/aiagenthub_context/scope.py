"""대화의 조회 조건. 사용자의 메시지에서 코드가 읽은 조건을 축마다 모아 글로 적는다.

규칙은 contracts/context/README.md의 "대화의 조회 조건"에 있다(ADR-T066-01, ADR-T074-01).

글에 들어가는 것은 패키지의 글과 연도, 분기의 숫자, 그리고 bindings.json에 적힌 도구 입력의
이름뿐이다. 사용자의 글을 옮기지 않는다.
코드는 "말하지 않았다"와 "말했는데 정의에 없다"를 가리지 못한다. 그래서 이어받았다고
단정하지 않고, 머리글에 두 경우를 나눠 적는다.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .mentions import Mention, mentions, year_words
from .names import normalize
from .package import DIMENSIONS, Package, TransferArguments, TransferWords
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
# 셈한 연도의 까닭을 적는 줄. 문장은 계약에 적힌 그대로다. 실제 모델로 잰 것이 이 문장이라
# 낱말과 두 숫자만 바뀐다. 조사 "은"도 바꾸지 않는다(ADR-T074-01).
_YEAR_WORD = (
    '- 연도의 말: 사용자가 말한 "{word}"은 앞에서 말한 {base}년에서 셈한 {year}년이다. '
    "{base}년이 아니라 {year}년으로 조회하고, 어느 해인지 다시 묻지 않는다."
)
# 전용 신청의 부서를 적는 줄(ADR-T114-01). 문장은 계약에 적힌 그대로다. 실제 모델로 잰 것이 이
# 문장이라 부서의 이름 둘과 입력의 이름 둘만 바뀐다. 조사("으로", "이고", "이다")도 바꾸지 않는다.
_TRANSFER_FROM = (
    '- 전용 신청의 부서: 이번 질문이 전용을 신청해 달라는 것이면, 사용자가 "{named}"의 예산에서 '
    "가져오라고 했으므로 보내는 부서({source})는 {named}이고 받는 부서({target})는 앞에서 말한 "
    "{earlier}이다. 신청해 달라는 것이 아니면 이 줄은 쓰지 않는다."
)
_TRANSFER_TO = (
    '- 전용 신청의 부서: 이번 질문이 전용을 신청해 달라는 것이면, 사용자가 "{named}"으로 '
    "보내라고 했으므로 받는 부서({target})는 {named}이고 보내는 부서({source})는 앞에서 말한 "
    "{earlier}이다. 신청해 달라는 것이 아니면 이 줄은 쓰지 않는다."
)
_DEPARTMENT_AXIS = "dimension.department"
_BUDGET_REACH = 3  # 부서의 이름 뒤로 예산을 이르는 말을 찾는 낱말의 수
_WORD_END = ".,!?~"  # 낱말 끝에서 떼는 문장 부호
_YEARS = range(2000, 2100)  # 숫자로 읽는 연도와 같은 범위. 셈한 해가 밖이면 읽지 못한 말이다
_QUERYABLE_KINDS = ("metric", "term")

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


@dataclass(frozen=True)
class _YearNote:
    """셈한 연도 하나의 까닭: 말(label), 바탕이 된 해, 셈한 해."""

    word: str
    base: int
    year: int


@dataclass(frozen=True)
class _Read:
    """메시지 하나에서 읽은 것.

    axes는 축마다의 값이다. 나온 순서이고 같은 것은 한 번만 든다. stated_year는 숫자로 읽은
    연도 가운데 마지막이고(뒤 메시지의 셈의 바탕이 된다) notes는 셈한 연도의 까닭이다.
    """

    axes: dict[str, list[str]]
    stated_year: int | None
    notes: tuple[_YearNote, ...]


def _computed_years(
    package: Package, message: str, base: int | None
) -> tuple[list[tuple[int, str]], tuple[_YearNote, ...]]:
    """연도의 말에서 셈한 (자리, 연도)와 그 까닭. 바탕이 없거나 범위 밖이면 읽지 못한 말이다."""
    if base is None:
        return [], ()
    values: list[tuple[int, str]] = []
    notes: list[_YearNote] = []
    for one in year_words(package, message):
        year = base + one.word.offset
        if year not in _YEARS:
            continue
        values.append((one.start, str(year)))
        if one.word.offset != 0:
            notes.append(_YearNote(one.word.label, base, year))
    return values, tuple(dict.fromkeys(notes))


def _read(package: Package, message: str, earlier_year: int | None) -> _Read:
    """메시지 하나를 읽는다. earlier_year는 앞 메시지들에서 숫자로 읽은 가장 나중 연도다."""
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
    # 바탕은 그 메시지에 숫자로 적은 연도 가운데 마지막(말보다 뒤에 있어도), 없으면 앞의 것이다.
    stated_year = int(years[-1][1]) if years else None
    base = stated_year if stated_year is not None else earlier_year
    computed, notes = _computed_years(package, message, base)
    if years or computed:
        found[_YEAR_AXIS] = [*years, *computed]
    axes = {
        axis: list(dict.fromkeys(value for _, value in sorted(values, key=lambda v: v[0])))
        for axis, values in found.items()
    }
    # 바탕이 된 해가 연도의 줄에 값으로 함께 있으면 그 말의 까닭은 적지 않는다. 적으면
    # 사용자가 물은 해를 조회하지 말라는 문장이 된다("2024년이랑 작년").
    written = axes.get(_YEAR_AXIS, [])
    kept = tuple(note for note in notes if str(note.base) not in written)
    return _Read(axes, stated_year, kept)


_WORDS_AFTER = re.compile(rf"(?: \S+){{0,{_BUDGET_REACH}}}")


def _starts(found: Iterable[Mention], kinds: tuple[str, ...] | None) -> dict[int, Mention]:
    """낱말이 시작하는 자리마다 거기서 시작하는 가장 긴 이름. kinds가 있으면 그 종류만 본다.

    종류는 축의 키(부서, 비목)와 정의의 종류(group, period, metric, …)다.
    """
    longest: dict[int, Mention] = {}
    for one in found:
        kind = one.dimension if one.ref is None else one.ref.partition(".")[0]
        if kinds is not None and kind not in kinds:
            continue
        if one.start not in longest or one.end > longest[one.start].end:
            longest[one.start] = one
    return longest


def _number_end(word: str) -> str | None:
    """숫자로 시작하는 낱말에서 ASCII 숫자와 쉼표를 뗀 나머지. 숫자로 시작하지 않으면 None이다."""
    if not word[:1].isascii() or not word[:1].isdigit():
        return None
    return word.lstrip("0123456789,")


def _side(
    package: Package, words: TransferWords, text: str, names: dict[int, Mention], end: int
) -> str | None:
    """부서의 이름이 끝난 자리(end) 뒤의 말로 그 부서가 어느 쪽인지 가린다. 모르면 None이다.

    이름에 바로 붙은 것이 받는 쪽의 말과 글자까지 같으면 받는 부서, 보내는 쪽의 말과 같으면
    보내는 부서다(문장 부호가 붙어도 가리지 않는다). 붙은 것이 없거나 이어 주는 말뿐이면, 뒤의
    세 낱말 안에 예산을 이르는 말에 보내는 쪽의 말이 붙은 낱말("예산에서", "비목에서",
    "국내출장비에서")이 있을 때 보내는 부서다. 그 낱말까지의 사이에는 사이에 와도 되는
    낱말(between), 비목과 기간의 이름, 연도와 분기만 올 수 있고 문장 부호가 붙으면 안 된다.
    떨어진 낱말로는 받는 부서를 가리지 않는다. names는 낱말의 자리마다의 비목과 기간의 이름이다.
    """
    # 붙은 것은 가장 긴 가리는 말보다 한 글자 더까지만 읽는다. 그보다 길면 가리는 말이 아니다.
    # 낱말 끝까지 읽으면 이름을 공백 없이 길게 이은 글에서 일이 길이의 제곱으로 는다.
    reach = max(len(one) for one in (*words.source, *words.target, *words.joins)) + 1
    glued = text[end : end + reach].partition(" ")[0]
    if len(glued) == reach:
        return None
    match = _WORDS_AFTER.match(text, end + len(glued))
    assert match is not None  # 빈 글에도 맞는 식이다
    if glued in words.target:
        return _TRANSFER_TO
    if glued in words.source:
        return _TRANSFER_FROM
    if glued and glued not in words.joins:
        return None
    at = match.start()
    for raw in match.group().split(" ")[1:]:
        at += 1  # 낱말 앞의 공백
        start, at = at, at + len(raw)
        word = raw.rstrip(_WORD_END)
        for marker in words.source:
            stem = word.removesuffix(marker)
            if stem == word or not stem:
                continue
            if stem in words.budget or package.resolve_expense_scope(stem) is not None:
                return _TRANSFER_FROM
        name = names.get(start)
        if raw in words.between or _number_end(raw) in words.period_ends:
            continue
        if name is not None and raw[name.end - start :] in ("", *words.joins):
            continue
        return None
    return None


def _all_words_known(words: TransferWords, text: str, names: dict[int, Mention], side: str) -> bool:
    """이번 메시지의 낱말이 모두 아는 낱말이고 금액이 하나는 있는지. 아니면 가리지 않는다.

    아는 낱말은 넷이다. 부서, 비목, 기간의 이름으로 시작하는 낱말(부서에는 가리는 말과 이어
    주는 말만, 다른 이름에는 보내는 쪽의 말, 이어 주는 말, objects만 붙을 수 있다). 숫자와 쉼표
    뒤에 number_ends(금액)나 period_ends(연도, 분기)의 말이 온 낱말. 예산을 이르는 말(붙는 말은
    다른 이름과 같다). other_words의 낱말과, 가려진 쪽(side)에 맞는 only_from이나 only_to의 낱말.
    지표와 말의 이름("부족", "편성")은 아는 낱말이 아니다. 방향을 뒤집는다. 모르는 낱말에는
    코드가 읽지 못한 부서("인사팀에서"), 뒤집는 말("받게"), 부정("가져오지 마")이 있을 수 있다.
    names는 낱말의 자리마다의 부서, 비목, 기간의 이름이다.
    """
    after_name = ("", *words.joins, *words.source, *words.objects)
    after_department = ("", *words.joins, *words.source, *words.target)
    sided = words.only_source if side == _TRANSFER_FROM else words.only_target
    amounts = 0
    for match in re.finditer(r"\S+", text):
        word = match.group().rstrip(_WORD_END)
        name = names.get(match.start())
        if name is not None:
            allowed = after_department if name.dimension == "department" else after_name
            if word[name.end - match.start() :] not in allowed:
                return False
        elif (end := _number_end(word)) is not None:
            if end in words.number_ends:
                amounts += 1
            elif end not in words.period_ends:
                return False
        elif word in words.other or word in words.between or word in sided:
            continue
        elif not any(
            word.startswith(noun) and word[len(noun) :] in after_name for noun in words.budget
        ):
            return False
    return amounts > 0


def _looked_up(package: Package, words: TransferWords, message: str) -> bool:
    """앞에서 부서를 말한 메시지가 조회하던 말인지. 낱말이 모두 조회의 낱말이어야 한다.

    조회의 낱말은 셋이다. 패키지의 이름(종류를 가리지 않는다)에 lookup_ends의 말이 붙거나
    아무것도 붙지 않은 낱말. 연도와 분기(period_ends). lookup_words의 낱말. 금액, 보내거나 받는
    쪽의 말이 붙은 이름, 그 밖의 낱말이 하나라도 있으면 조회하던 말이 아니다("영업3팀 300,000원
    끌어와 줘", "영업3팀은 빼고 생각하자"). 신청의 말이나 물리는 말이 있어도 아니다.
    """
    text = normalize(message)
    if any(word in text for word in (*words.request, *words.negations)):
        return False
    names = _starts(mentions(package, message), None)
    after_name = ("", *words.lookup_ends)
    for match in re.finditer(r"\S+", text):
        word = match.group().rstrip(_WORD_END)
        name = names.get(match.start())
        if name is not None:
            if word[name.end - match.start() :] not in after_name:
                return False
        elif _number_end(word) in words.period_ends or word in words.lookup_words:
            continue
        else:
            return False
    return True


def _transfer_line(
    package: Package,
    message: str,
    found: Iterable[Mention],
    earlier: list[str],
    earlier_messages: list[str],
    arguments: TransferArguments | None,
) -> str | None:
    """전용 신청의 부서를 적는 줄. 적지 않을 때는 None이다(계약의 "대화의 조회 조건").

    found는 이번 메시지의 이름의 자리, earlier_messages는 이번 메시지 앞의 메시지 모두,
    earlier는 그 가운데 마지막 메시지에서 읽은 부서 축의 값이다.

    적는 때는 일곱이 모두 맞을 때다. 에이전트에 두 부서를 받는 도구가 있다(arguments). 패키지에
    가리는 말이 있고 이번 메시지에 신청의 말이 있으며 물리거나 고치는 말은 없다. 이번 메시지가
    부서를 하나만, 비목을 많아야 하나만 말했다(묶음은 부서가 아니다). 앞의 메시지 어디에도
    신청의 말이 없다. 바로 앞의 메시지가 조회하던 말이고 거기서 말한 부서가 하나이며 이번
    부서와 다르다. 이름 뒤의 말로 어느 쪽인지 가려진다. 이번 메시지의 낱말이 모두 아는 낱말이고
    금액이 있다. 하나라도 아니면 적지 않고 모델에게 맡긴다. 틀린 줄은 모델이 그대로 따르므로,
    틀리게 가리기보다 적지 않는 쪽을 고른다.
    """
    words = package.transfer_words()
    if arguments is None or words is None or not earlier_messages:
        return None
    text = normalize(message)
    if not any(word in text for word in words.request):
        return None
    if any(word in text for word in words.negations):
        return None
    if any(word in normalize(one) for one in earlier_messages for word in words.request):
        return None
    departments = package.dimension_values("department")
    mentioned = list(found)
    named: list[Mention] = []
    expenses: set[str | None] = set()
    for one in mentioned:
        if one.dimension == "department":
            named.append(one)
        elif one.dimension is not None:
            expenses.add(one.value)
        elif one.ref is not None and one.ref.startswith("group."):
            if package.definition(one.ref)["dimension"] == "department":
                return None
            expenses.add(one.ref)
    if len({one.value for one in named}) != 1 or len(earlier) != 1 or len(expenses) > 1:
        return None
    if earlier[0] == named[0].value or earlier[0] not in departments:
        return None
    if not _looked_up(package, words, earlier_messages[-1]):
        return None
    between = _starts(mentioned, (DIMENSIONS[1], "group", "period"))
    # 같은 부서를 두 번 말했으면 모든 자리가 같은 쪽으로 가려질 때만 적는다.
    sides = {_side(package, words, text, between, one.end) for one in named}
    side = sides.pop()
    if sides or side is None:
        return None
    if not _all_words_known(
        words, text, _starts(mentioned, (*DIMENSIONS, "group", "period")), side
    ):
        return None
    return side.format(
        named=named[0].value,
        earlier=earlier[0],
        source=arguments.source,
        target=arguments.target,
    )


def _axis_labels(package: Package) -> dict[str, str]:
    """적는 순서의 (축의 키, 적는 이름). 부서와 비목의 이름은 패키지의 것이다."""
    dimensions = {f"dimension.{d}": package.doc["dimensions"][d]["label"] for d in DIMENSIONS}
    return dimensions | _FIXED_LABELS


def _labels(package: Package, found: Iterable[Mention], kinds: tuple[str, ...]) -> list[str]:
    refs = (one.ref for one in found if one.ref and one.ref.partition(".")[0] in kinds)
    return list(dict.fromkeys(package.definition(ref)["label"] for ref in refs))


def _queryable_words(package: Package, refs: Iterable[str]) -> list[str]:
    """도구가 지표로 푸는 이름. 풀리지 않는 말은 그 말이 기대는 정의(uses)로 바꿔 적는다.

    지표와 말(terms)만 본다. 그 label이 "이름 풀기"로 지표가 되면 그 label을 적고 그 아래로는
    더 따라가지 않는다. 되지 않으면 uses에 적힌 순서로, 깊이 먼저 따라간다. 한 번 본 정의는
    다시 따라가지 않는다(검사는 uses가 서로를 가리키는 것을 막지 않는다). 같은 이름은 한 번만
    적는다. 모델이 이 말을 그대로 조회에 넘기므로 넘겨도 풀리는 것만 적는다(ADR-T074-01).
    """
    words: dict[str, None] = {}
    seen: set[str] = set()
    pending = list(refs)[::-1]  # 맨 끝이 다음에 볼 것이다. 겹쳐 부르지 않아 깊은 사슬에도 돈다
    while pending:
        ref = pending.pop()
        if ref in seen or ref.partition(".")[0] not in _QUERYABLE_KINDS:
            continue
        seen.add(ref)
        body = package.definition(ref)
        if package.resolve_metric(body["label"]) is not None:
            words.setdefault(body["label"])
        else:
            pending.extend(reversed(body.get("uses", [])))
    return list(words)


def conversation_scope(
    package: Package,
    user_messages: Iterable[str],
    transfer: TransferArguments | None = None,
) -> str:
    """지침과 용어 정의 뒤에 붙일 글. 붙이지 않을 때는 빈 글이다.

    붙이는 때는 둘이다. 앞 질문의 것으로 적은 축이 있거나, 축이 하나라도 있고 이번 질문에
    지표의 말이 없다는 줄을 적을 때다. 셈한 연도의 까닭의 줄만으로는 붙이는 때가 늘지 않는다.
    전용 신청의 부서를 적는 줄은 앞에서 말한 부서를 쓰므로 앞 질문의 것으로 적은 축으로 친다.
    transfer는 에이전트의 도구 가운데 두 부서를 받는 도구의 입력 이름이다. 없으면 그 줄을 적지
    않는다. 같은 입력이면 늘 같은 글이 나온다.
    """
    messages = list(user_messages)
    if not messages:
        return ""
    last = len(messages) - 1
    latest: dict[str, tuple[int, list[str]]] = {}
    stated_year: int | None = None  # 숫자로 읽은 가장 나중 연도. 셈한 연도는 바탕이 되지 않는다
    year_notes: tuple[_YearNote, ...] = ()  # 지금 연도의 줄을 만든 메시지의 것
    earlier_departments: list[str] = []  # 이번 메시지 바로 앞의 메시지에서 읽은 부서 축의 값
    for index, message in enumerate(messages):
        if index == last and latest.get(_DEPARTMENT_AXIS, (None, []))[0] == last - 1:
            earlier_departments = latest[_DEPARTMENT_AXIS][1]
        read = _read(package, message, stated_year)
        for axis, values in read.axes.items():
            latest[axis] = (index, values)
        if _YEAR_AXIS in read.axes:
            year_notes = read.notes
        if read.stated_year is not None:
            stated_year = read.stated_year
    lines = [
        f"- {label}: {', '.join(latest[axis][1])} "
        f"({_THIS if latest[axis][0] == last else _EARLIER})"
        for axis, label in _axis_labels(package).items()
        if axis in latest
    ]
    if not lines:
        return ""
    current = mentions(package, messages[last])
    transfer_line = _transfer_line(
        package,
        messages[last],
        current,
        earlier_departments,
        messages[:last],
        transfer,
    )
    carried = transfer_line is not None or any(index != last for index, _ in latest.values())
    named = [
        one.ref for one in current if one.ref and one.ref.partition(".")[0] in _QUERYABLE_KINDS
    ]
    words = _queryable_words(package, named)
    if words:
        if not carried:
            return ""
        lines.append(f"- 지표의 말: {', '.join(words)} ({_THIS})")
    elif not named and not _labels(package, current, ("concept",)):
        note = _NO_METRIC_WORD
        earlier = _queryable_words(package, asked_words(package, messages[:last]))
        if earlier:
            note = f"{note} {_KEEPS_EARLIER.format(words=', '.join(earlier))}"
        lines.append(f"- 지표의 말: {note}")
    elif not carried:
        # 뜻풀이만 물은 질문("규정 초과액은?")은 정의된 말을 물은 것이다. 줄을 적지 않는다.
        # 지표로 풀리는 이름에 닿지 못한 말만 있는 질문도 같다.
        return ""
    lines += [
        _YEAR_WORD.format(word=note.word, base=note.base, year=note.year) for note in year_notes
    ]
    if transfer_line is not None:
        lines.append(transfer_line)  # 맨 끝에 둔다. 잰 자리가 여기다
    return "\n".join([SCOPE_HEADING, "", _INTRO, "", *lines])
