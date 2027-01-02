#!/usr/bin/env python3
"""콘솔의 화면(apps/console/web)에서 도구가 보지 않는 두 가지를 본다. check-console-web.sh가 부른다.

python3 scripts/check_console_web.py packages [package-lock.json]   꾸러미의 라이선스와 받는 곳
python3 scripts/check_console_web.py build [dist]                   만든 파일의 꼴

표준 라이브러리만 쓴다.
"""

import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

WEB = Path(__file__).resolve().parents[1] / "apps/console/web"
REGISTRY = "https://registry.npmjs.org/"

# docs/02-decision-policy.md의 허용 목록. 늘리는 것은 사람 결정(L0)이고 그 문서를 먼저 고친다.
# 둘이 같은지는 scripts/tests/test_check_console_web.py가 본다.
# psycopg에만 허용한 LGPL-3.0은 넣지 않는다.
BSD = {"BSD-2-Clause", "BSD-3-Clause"}
ALLOWED = BSD | {
    "0BSD",
    "Apache-2.0",
    "BSL-1.0",
    "BlueOak-1.0.0",
    "CC-BY-4.0",
    "CC0-1.0",
    "CNRI-Python",
    "ISC",
    "MIT",
    "MIT-0",
    "MIT-CMU",
    "MPL-2.0",
    "PSF-2.0",
    "PostgreSQL",
    "Python-2.0",
    "Unicode-3.0",
    "Unlicense",
    "Zlib",
}


def allowed(expression: str) -> bool:
    """SPDX 식이 허용 목록으로 채워지는가. OR은 하나만, AND는 모두 맞아야 한다.

    WITH(예외가 붙은 것)와 읽지 못한 식은 허용하지 않는다.
    """
    tokens = re.findall(r"[()]|[^\s()]+", expression)

    def either() -> bool:
        result = both()
        while tokens and tokens[0] == "OR":
            tokens.pop(0)
            result = both() or result  # 뒤의 것도 읽어야 해서 부르는 것이 먼저다
        return result

    def both() -> bool:
        result = one()
        while tokens and tokens[0] == "AND":
            tokens.pop(0)
            result = one() and result
        return result

    def one() -> bool:
        token = tokens.pop(0) if tokens else ""
        if token == "(":
            result = either()
            if not tokens or tokens.pop(0) != ")":
                raise ValueError
            return result
        if token in ("", ")", "AND", "OR", "WITH"):
            raise ValueError
        return token in ALLOWED

    try:
        result = either()
    except ValueError:
        return False
    return result and not tokens


def package_problems(lock: dict[str, Any]) -> list[str]:
    """잠금 파일의 모든 꾸러미를 본다. 이 컴퓨터에 설치되지 않는 다른 플랫폼의 것도 든다."""
    if lock.get("lockfileVersion") != 3:
        return ["lockfileVersion이 3이 아니다. 이 검사가 읽는 꼴이 아니다"]
    packages = {path: entry for path, entry in lock.get("packages", {}).items() if path}
    if not packages:
        return ["잠금 파일에 꾸러미가 없다"]
    found = []
    for path, entry in packages.items():
        name = f"{path.rpartition('node_modules/')[2]}@{entry.get('version')}"
        license_ = entry.get("license")
        if not isinstance(license_, str) or not allowed(license_):
            found.append(f"{name}: 라이선스 {license_!r}은 허용 목록에 없다")
        if not str(entry.get("resolved")).startswith(REGISTRY) or not entry.get("integrity"):
            found.append(f"{name}: npm 저장소의 주소나 해시(integrity)가 없다")
    return found


class _Page(HTMLParser):
    """index.html에서 부르는 주소와, 글 안에 든 스크립트와 모양을 모은다."""

    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.inline: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        given = dict(attrs)
        if tag == "style" or (tag == "script" and not given.get("src")):
            self.inline.append(f"<{tag}>")
        self.inline += [name for name in given if name == "style" or name.startswith("on")]
        self.links += [given[name] or "" for name in ("src", "href") if name in given]


def build_problems(dist: Path) -> list[str]:
    """만든 디렉터리의 꼴. contracts/console/README.md의 "화면의 파일"이 정한 것이다."""
    index, assets = dist / "index.html", dist / "assets"
    if not index.is_file() or not assets.is_dir():
        return ["index.html이나 assets/가 없다"]
    found = [
        f"{path.name}: index.html과 assets/ 말고는 내지 않는다"
        for path in sorted(dist.iterdir())
        if path not in (index, assets)
    ]
    names = set()
    for path in sorted(assets.iterdir()):
        names.add(f"/assets/{path.name}")
        if not path.is_file():
            found.append(f"assets/{path.name}: assets/는 한 층이다")
        elif not re.fullmatch(r"[A-Za-z0-9._-]+-[A-Za-z0-9_-]{8}\.[a-z0-9]+", path.name, re.ASCII):
            found.append(f"assets/{path.name}: 이름에 내용의 해시가 없거나 쓸 수 없는 글자가 있다")
        elif path.suffix == ".css":
            urls = re.findall(
                r"""(?:url\(\s*["']?|@import\s*["'])([^"')]*)""", path.read_text("utf-8"), re.I
            )
            found += [
                f"assets/{path.name}: {url[:80]!r}은 /assets/의 것이 아니다"
                for url in urls
                if not url.startswith("/assets/")
            ]
    page = _Page()
    page.feed(index.read_text("utf-8"))
    found += [f"index.html: 인라인 {what}은 CSP가 막는다" for what in page.inline]
    found += [
        f"index.html: {link[:80]!r}은 함께 낸 파일이 아니다"
        for link in page.links
        if link not in names
    ]
    if not any(link.endswith(".js") for link in page.links):
        found.append("index.html: 부르는 스크립트가 없다")
    return found


def main(args: list[str]) -> int:
    match args:
        case ["packages", *rest] if len(rest) < 2:
            path = Path(*rest) if rest else WEB / "package-lock.json"
            found = package_problems(json.loads(path.read_text("utf-8")))
            if path.with_name("npm-shrinkwrap.json").exists():
                found.append("옆에 npm-shrinkwrap.json이 있다. npm ci가 이 파일 대신 그것을 쓴다")
        case ["build", *rest] if len(rest) < 2:
            path = Path(*rest) if rest else WEB / "dist"
            found = build_problems(path)
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    for problem in found:
        print(f"{path.name}: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
