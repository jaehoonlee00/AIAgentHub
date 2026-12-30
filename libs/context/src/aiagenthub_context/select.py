"""정의를 고르고 모델에게 줄 글을 만든다.

규칙은 contracts/context/README.md의 "고르기와 붙이기"에 있다.

사용자가 쓴 말은 어느 정의를 고를지만 정한다. 글에 들어가는 것은 패키지의 글뿐이다.
source, 계약, 키로 적은 식은 넣지 않는다.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from .mentions import mentioned_refs
from .package import SECTIONS, Package

HEADING = "## 용어 정의"
_KIND_ORDER = {kind: index for index, (kind, _) in enumerate(SECTIONS)}
_ASKED_KINDS = ("metric", "term")


class UnknownDefinitionError(ValueError):
    """always에 패키지에 없거나 고를 수 없는 id가 있다. 하네스의 agent_definition_invalid다."""


@dataclass(frozen=True)
class Selection:
    """고른 정의. refs는 붙이는 순서의 id, stamps는 <id>@<해시>, text는 붙일 글이다.

    고른 정의가 하나도 없으면 text가 빈 글이고, 그때는 붙이지 않는다.
    """

    package: str
    version: str
    refs: tuple[str, ...]
    stamps: tuple[str, ...]
    text: str


def _split(ref: str) -> tuple[str, str]:
    kind, _, key = ref.partition(".")
    return kind, key


def _depends_on(package: Package, ref: str) -> list[str]:
    kind, key = _split(ref)
    body = package.definition(ref)
    if kind == "metric":
        return [] if package.is_base(key) else [f"metric.{k}" for k in package.base_metrics(key)]
    if kind == "term":
        metric = [f"metric.{body['metric']}"] if "metric" in body else []
        return [*metric, *body.get("uses", [])]
    if kind == "concept":
        return list(body.get("uses", []))
    return []


def select_refs(
    package: Package, always: Iterable[str], user_messages: Iterable[str]
) -> tuple[str, ...]:
    """고르기. always의 정의, 사용자 메시지에 label이나 aliases가 나온 정의, 그것들이 기대는 정의.

    더 긴 이름에 덮인 이름은 나온 것으로 보지 않는다("이름의 자리").

    user_messages에는 그 세션의 사용자 메시지만 준다. 모델의 답과 도구 결과는 주지 않는다.
    """
    chosen: set[str] = set()
    for ref in always:
        kind, _ = _split(ref)
        if kind not in _KIND_ORDER or not package.has(ref):
            raise UnknownDefinitionError(f"패키지 {package.id}에 없는 정의다: {ref}")
        chosen.add(ref)
    for message in user_messages:
        chosen.update(mentioned_refs(package, message))
    return _ordered(_with_dependencies(package, chosen))


def _with_dependencies(package: Package, refs: Iterable[str]) -> set[str]:
    """고르기의 3번. 그 정의들이 기대는 정의까지 더한다."""
    chosen = set(refs)
    pending = list(chosen)
    while pending:
        for ref in _depends_on(package, pending.pop()):
            if ref not in chosen:
                chosen.add(ref)
                pending.append(ref)
    return chosen


def _ordered(refs: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(refs, key=lambda ref: (_KIND_ORDER[_split(ref)[0]], _split(ref)[1])))


def asked_words(package: Package, user_messages: Iterable[str]) -> tuple[str, ...]:
    """뒤에서부터 보아 지표나 말의 이름이 나온 첫 메시지의 지표와 말. 나온 순서다."""
    for message in reversed(list(user_messages)):
        refs = mentioned_refs(package, message)
        words = tuple(ref for ref in refs if _split(ref)[0] in _ASKED_KINDS)
        if words:
            return words
    return ()


def asked_metrics(package: Package, user_messages: Iterable[str]) -> frozenset[str]:
    """물은 지표(contracts/context/README.md의 "물은 지표"). 지표의 id다.

    어느 메시지에도 지표나 말의 이름이 없으면 비어 있다. always는 넣지 않는다.
    """
    chosen = _with_dependencies(package, asked_words(package, user_messages))
    return frozenset(ref for ref in chosen if _split(ref)[0] == "metric")


def _quarters(quarters: Iterable[int]) -> str:
    return ", ".join(f"{quarter}분기" for quarter in quarters)


def _body_text(package: Package, kind: str, key: str, body: Mapping[str, Any]) -> str:
    if kind in ("dimension", "group", "period"):
        if kind == "dimension":
            listed = ", ".join(body["values"])
        elif kind == "group":
            listed = ", ".join(body["members"])
        else:
            listed = _quarters(body["quarters"])
        return f"{listed}. {body['description']}" if "description" in body else listed
    parts: list[str] = [body["description"]]
    if kind == "metric" and not package.is_base(key):
        parts.append(f"식: {package.formula_text(key)}")
        if package.metric_unit(key) == "percent":
            parts.append("단위: 퍼센트")
        if "floor" in body:
            parts.append(f"최솟값: {body['floor']}")
    if kind == "term" and "metric" in body:
        parts.append(f"가리키는 지표: {package.metric(body['metric'])['label']}")
    return " ".join(parts)


def render_line(package: Package, ref: str) -> str:
    """정의 하나의 한 줄. `- [<id>@<해시>] `로 시작한다."""
    kind, key = _split(ref)
    body = package.definition(ref)
    aliases = body.get("aliases", [])
    name = body["label"] if not aliases else f"{body['label']} ({', '.join(aliases)})"
    return f"- [{package.stamp(ref)}] {name}: {_body_text(package, kind, key, body)}"


def render(package: Package, refs: Iterable[str]) -> str:
    """에이전트의 지침 뒤에 붙일 글. 정의가 하나도 없으면 빈 글이다."""
    lines = [render_line(package, ref) for ref in refs]
    if not lines:
        return ""
    header = f"컨텍스트 패키지: {package.id}@{package.version}"
    return "\n".join([HEADING, "", header, "", *lines])


def select(package: Package, always: Iterable[str], user_messages: Iterable[str]) -> Selection:
    """고르고 글까지 만든다. 같은 입력이면 늘 같은 글이 나온다."""
    refs = select_refs(package, always, user_messages)
    return Selection(
        package=package.id,
        version=package.version,
        refs=refs,
        stamps=tuple(package.stamp(ref) for ref in refs),
        text=render(package, refs),
    )
