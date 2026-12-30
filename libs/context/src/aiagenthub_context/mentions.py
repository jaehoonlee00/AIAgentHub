"""메시지에서 이름이 나온 자리를 찾는다.

규칙은 contracts/context/README.md의 "이름의 자리"에 있다. 고르기, 물은 지표, 대화의 조회
조건이 모두 이것으로 찾는다. 낱말을 코드에 적지 않는다. 이름은 모두 패키지의 것이다.
"""

from dataclasses import dataclass

from .names import normalize
from .package import DIMENSIONS, SECTIONS, Package

_SECTION_OF = dict(SECTIONS)
MATCHED_KINDS = ("group", "period", "metric", "term", "concept")  # 축은 말로 찾지 않는다


@dataclass(frozen=True)
class Mention:
    """맞추는 꼴로 바꾼 메시지에서 이름 하나가 나온 자리.

    ref는 정의의 id다. 축의 값이면 None이고 dimension과 value에 그 축과 값이 있다.
    """

    start: int
    end: int
    ref: str | None = None
    dimension: str | None = None
    value: str | None = None


def _names(package: Package) -> list[tuple[str, Mention]]:
    """(맞추는 꼴의 이름, 가리키는 것). 키는 이름으로 치지 않는다."""
    found: list[tuple[str, Mention]] = []
    for kind in MATCHED_KINDS:
        for key, body in (package.doc.get(_SECTION_OF[kind]) or {}).items():
            names = dict.fromkeys(normalize(n) for n in (body["label"], *body.get("aliases", [])))
            found += [(name, Mention(0, 0, ref=f"{kind}.{key}")) for name in names if name]
    for dimension in DIMENSIONS:
        for value in package.dimension_values(dimension):
            if name := normalize(value):
                found.append((name, Mention(0, 0, dimension=dimension, value=value)))
    return found


def mentions(package: Package, message: str) -> list[Mention]:
    """더 긴 이름에 덮이지 않은 이름의 자리. 나온 순서다.

    다른 이름의 더 긴 자리 안에 통째로 든 자리를 버린다. 길이가 같은 자리와 일부만 겹친
    자리는 버리지 않는다. 축의 값은 정의로 고르지 않지만 짧은 이름을 덮는다.
    """
    text = normalize(message)
    found: list[Mention] = []
    for name, target in _names(package):
        start = text.find(name)
        while start != -1:
            end = start + len(name)
            found.append(
                Mention(start, end, target.ref, target.dimension, target.value),
            )
            start = text.find(name, start + 1)
    # 긴 글에서도 자리의 수에 비례하는 일만 하도록, 시작이 앞선 순서로 훑으며 견준다.
    found.sort(key=lambda one: (one.start, -one.end, one.ref or "", one.value or ""))
    kept: list[Mention] = []
    reach = 0  # 더 앞에서 시작한 자리들이 닿은 가장 먼 끝
    index = 0
    while index < len(found):
        start = found[index].start
        longest = found[index].end  # 같은 곳에서 시작한 자리 가운데 가장 먼 끝
        while index < len(found) and found[index].start == start:
            one = found[index]
            if one.end > reach and one.end == longest:
                kept.append(one)
            index += 1
        reach = max(reach, longest)
    return kept


def mentioned_refs(package: Package, message: str) -> list[str]:
    """메시지에 이름이 나온 정의의 id. 나온 순서이고 같은 것은 한 번만 든다."""
    refs = (one.ref for one in mentions(package, message) if one.ref is not None)
    return list(dict.fromkeys(refs))
