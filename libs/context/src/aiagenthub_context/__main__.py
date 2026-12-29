"""검사 명령: python -m aiagenthub_context check [디렉터리] [--tools-dir 디렉터리]

끝나는 코드는 contracts/context/README.md의 "검사"에 있다. 0 모두 맞다, 1 틀린 패키지가 있다,
2 검사할 수 없다.
"""

import argparse
import sys
from collections.abc import Sequence

from .loader import ContextDirectoryError, check_packages

DEFAULT_PACKAGES_DIR = "packages/context"
DEFAULT_TOOLS_DIR = "contracts/tools"


def _printable(line: str) -> str:
    """파일에서 온 글이 터미널을 건드리지 못하게, 찍을 수 없는 글자를 \\uXXXX 꼴로 바꾼다."""
    return "".join(
        ch if ch.isprintable() else ch.encode("unicode_escape").decode("ascii") for ch in line
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aiagenthub_context")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="컨텍스트 패키지를 검사한다")
    check.add_argument("directory", nargs="?", default=DEFAULT_PACKAGES_DIR)
    check.add_argument("--tools-dir", default=DEFAULT_TOOLS_DIR)
    args = parser.parse_args(argv)
    try:
        report = check_packages(args.directory, tools_dir=args.tools_dir)
    except ContextDirectoryError as exc:
        print(_printable(str(exc)), file=sys.stderr)
        return 2
    if not report.ok:
        for problem in report.problems:
            print(_printable(problem.line()))
        return 1
    for package in report.packages.values():
        print(f"{package.id}@{package.version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
