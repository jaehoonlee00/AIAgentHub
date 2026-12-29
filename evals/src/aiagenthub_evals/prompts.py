"""모델이 받은 요청에 하네스가 붙인 정의를 읽는다.

붙이는 글의 꼴은 contracts/context/README.md의 "고르기와 붙이기"에 있다.
"""

import re
from dataclasses import dataclass
from typing import Any

PACKAGE_LINE = re.compile(
    r"^컨텍스트 패키지: ([a-z0-9][a-z0-9-]{0,39})@([0-9a-f]{64})$", re.MULTILINE
)
DEFINITION = re.compile(
    r"- \[((?:dimension|group|period|metric|term|concept)\.[a-z][a-z0-9_]{0,39})"
    r"@([0-9a-f]{12})\] (.+)"
)


@dataclass(frozen=True)
class Injected:
    package: str
    version: str
    refs: tuple[str, ...]  # 붙은 순서대로 id@해시. 모델 호출 스팬의 definitions와 견준다
    texts: dict[str, str]  # 정의의 id마다 그 줄의 글

    @property
    def ids(self) -> set[str]:
        return set(self.texts)


def system_text(request: dict[str, Any]) -> str:
    """요청의 시스템 메시지를 이은 글. request는 FakeModel.requests()의 한 건이다."""
    texts = []
    for message in request["body"]["messages"]:
        if message["role"] != "system":
            continue
        content = message["content"]
        parts = [{"text": content}] if isinstance(content, str) else content
        texts += [part["text"] for part in parts]
    return "\n".join(texts)


def tool_names(request: dict[str, Any]) -> list[str]:
    """요청에서 모델에게 보인 도구의 이름."""
    return [tool["function"]["name"] for tool in request["body"].get("tools", [])]


def injected(request: dict[str, Any]) -> Injected | None:
    """붙은 정의. 붙은 글이 없으면 None이고, 꼴이 계약과 다르면 ValueError다."""
    text = system_text(request)
    heads = list(PACKAGE_LINE.finditer(text))
    if not heads:
        if any(DEFINITION.fullmatch(line) for line in text.split("\n")):
            raise ValueError("정의는 있는데 패키지의 판을 적은 줄이 없다")
        return None
    if len(heads) > 1:
        raise ValueError("패키지의 판을 적은 줄이 여럿이다")
    [head] = heads
    refs, texts = [], {}
    for line in text[head.end() :].split("\n"):
        if not line.startswith("- ["):
            continue
        if not (found := DEFINITION.fullmatch(line)):
            raise ValueError(f"정의의 줄이 계약과 다르다: {line}")
        if found[1] in texts:
            raise ValueError(f"같은 정의가 두 번 붙었다: {found[1]}")
        refs.append(f"{found[1]}@{found[2]}")
        texts[found[1]] = found[3]
    return Injected(head[1], head[2], tuple(refs), texts)
