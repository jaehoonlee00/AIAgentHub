"""패키지의 디렉터리를 읽고 검사한다. 검사 명령과 서비스의 시작이 같은 이 코드를 쓴다.

끝나는 꼴은 contracts/context/README.md의 "읽는 때"와 "검사"에 있다.
파일만 읽는다. DB, 네트워크, 모델을 부르지 않는다.
"""

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .package import Package
from .validate import Problem, Tools, validate_document
from .yamlio import PackageFileError, read_package_file

PACKAGE_FILE = "package.yaml"
MAX_TOOL_FILE_BYTES = 1024 * 1024


class ContextDirectoryError(Exception):
    """검사할 수 없다. 디렉터리가 없거나 읽을 수 없거나, 패키지가 하나도 없다.

    서비스에서는 CONTEXT_PACKAGES_DIR의 config.invalid, 검사 명령에서는 끝나는 코드 2다.
    """


@dataclass(frozen=True)
class PackageProblem:
    """틀린 곳 하나. package는 디렉터리 이름이다."""

    package: str
    where: str
    reason: str

    def line(self) -> str:
        """검사 명령이 내는 한 줄."""
        if not self.where:
            return f"{self.package}/{PACKAGE_FILE}: {self.reason}"
        return f"{self.package}/{PACKAGE_FILE}: {self.where}: {self.reason}"


@dataclass(frozen=True)
class CheckReport:
    """디렉터리를 검사한 결과. packages에는 맞는 패키지만 든다(id 순)."""

    packages: Mapping[str, Package]
    problems: tuple[PackageProblem, ...]
    # 읽다 예상 밖의 예외가 난 패키지(디렉터리 이름)마다 그 예외의 종류(클래스 이름).
    # 패키지 하나를 한 번만 감싸므로 패키지마다 많아야 하나다. 예외의 글은 어디에도 두지 않는다.
    error_types: Mapping[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.problems

    def problem_counts(self) -> dict[str, int]:
        """틀린 패키지(디렉터리 이름)마다 틀린 곳의 수. context.invalid 로그에 쓴다."""
        counts: dict[str, int] = {}
        for problem in self.problems:
            counts[problem.package] = counts.get(problem.package, 0) + 1
        return counts

    def invalid_fields(self) -> list[dict[str, str | int]]:
        """틀린 패키지마다 context.invalid 로그의 항목. 서비스는 이것을 그대로 남긴다.

        package와 problems(틀린 곳의 수)가 있고, 읽다 예상 밖의 예외가 난 패키지에만
        error_type(클래스 이름)이 더 있다. 틀린 곳의 내용은 넣지 않는다.
        """
        lines: list[dict[str, str | int]] = []
        for name, count in self.problem_counts().items():
            fields: dict[str, str | int] = {"package": name, "problems": count}
            if name in self.error_types:
                fields["error_type"] = self.error_types[name]
            lines.append(fields)
        return lines


class InvalidPackagesError(Exception):
    """검사에 실패한 패키지가 있다. 서비스는 패키지마다 context.invalid를 남기고 뜨지 않는다.

    틀린 곳의 내용은 report에 있다. 로그에는 report.invalid_fields()만 넣는다.
    """

    def __init__(self, report: CheckReport) -> None:
        # 디렉터리 이름도 파일에서 온 글이다. 예외의 글에는 수만 넣는다.
        super().__init__(f"틀린 패키지 {len(report.problem_counts())}개")
        self.report = report


def _package_directories(directory: Path) -> list[str]:
    try:
        with os.scandir(directory) as entries:
            names = [e.name for e in entries if not e.name.startswith(".") and e.is_dir()]
    except OSError as exc:
        reason = "없다" if isinstance(exc, FileNotFoundError) else "읽을 수 없다"
        raise ContextDirectoryError(f"패키지의 디렉터리가 {reason}: {directory}") from None
    if not names:
        raise ContextDirectoryError(f"패키지의 디렉터리에 패키지가 하나도 없다: {directory}")
    return sorted(names)


def load_tools(tools_dir: Path) -> dict[str, frozenset[str]]:
    """도구 파일(contracts/tools/*.json)에서 도구마다 inputSchema의 항목 이름을 읽는다.

    디렉터리나 파일을 읽을 수 없으면 ContextDirectoryError다(끝나는 코드 2).
    """
    tools: dict[str, frozenset[str]] = {}
    try:
        paths = sorted(p for p in tools_dir.iterdir() if p.suffix == ".json" and p.is_file())
        for path in paths:
            with path.open("rb") as handle:
                raw = handle.read(MAX_TOOL_FILE_BYTES + 1)
            if len(raw) > MAX_TOOL_FILE_BYTES:
                raise ContextDirectoryError(f"도구 파일이 너무 크다: {path}")
            try:
                data = json.loads(raw.decode("utf-8"))
                for tool in data["tools"]:
                    tools[tool["name"]] = frozenset(tool["inputSchema"].get("properties", {}))
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                raise ContextDirectoryError(f"도구 파일을 읽을 수 없다: {path}") from None
    except OSError as exc:
        reason = "없다" if isinstance(exc, FileNotFoundError) else "읽을 수 없다"
        raise ContextDirectoryError(f"도구 파일의 디렉터리가 {reason}: {tools_dir}") from None
    return tools


def _check_one(
    root: Path,
    name: str,
    bindings: Mapping[str, Any] | None,
    tools: Tools | None,
    contract_owner: dict[str, str],
) -> tuple[list[Problem], Package | None]:
    """패키지 하나를 읽어 검사한다. 맞으면 Package를, 틀리면 틀린 곳을 돌려준다."""
    try:
        doc = read_package_file(root / name / PACKAGE_FILE)
    except FileNotFoundError:
        return [Problem("", "파일이 없다")], None
    except PackageFileError as exc:
        return [Problem(where, reason) for where, reason in exc.problems], None
    found = validate_document(doc, directory_name=name, bindings=bindings, tools=tools)
    if found:
        return found, None
    package = Package(id=name, doc=doc)
    # 도구 하나에 계약이 하나다. 패키지가 여럿이어도 같다(규칙 7의 나).
    # 겹쳐서 틀린 패키지도 자기의 다른 도구는 차지한다. 그래야 뒤의 패키지와 겹치는 것이
    # 앞의 것을 고친 뒤가 아니라 한 번에 드러난다. 틀린 패키지가 느는 쪽으로만 간다.
    for contract_key, contract in (doc.get("contracts") or {}).items():
        owner = contract_owner.setdefault(contract["tool"], name)
        if owner != name:
            found.append(
                Problem(
                    f"contracts.{contract_key}.tool",
                    f"도구 '{contract['tool']}'의 계약이 패키지 {owner}에도 있다",
                )
            )
    if found:
        return found, None
    return [], package


def check_packages(
    directory: str | os.PathLike[str],
    *,
    tools_dir: str | os.PathLike[str] | None = None,
    bindings: Mapping[str, Any] | None = None,
) -> CheckReport:
    """디렉터리 바로 아래의 패키지를 모두 읽어 검사한다.

    tools_dir을 주면 규칙 7의 (가)도 본다(검사 명령). 서비스는 주지 않는다.
    검사할 수 없으면 ContextDirectoryError다.
    """
    root = Path(directory)
    names = _package_directories(root)
    tools: Tools | None = load_tools(Path(tools_dir)) if tools_dir is not None else None
    packages: dict[str, Package] = {}
    problems: list[PackageProblem] = []
    error_types: dict[str, str] = {}
    contract_owner: dict[str, str] = {}  # 도구의 이름 -> 그 계약을 가진 패키지
    for name in names:
        try:
            found, package = _check_one(root, name, bindings, tools, contract_owner)
        except Exception as exc:  # noqa: BLE001
            # 마지막 막. 패키지 하나를 읽다 난 예상 밖의 예외를 그 패키지의 틀린 곳으로 바꾼다.
            # 예외의 글에는 파일의 내용이 실릴 수 있어서 종류만 적는다.
            # 클래스 이름은 코드에 있는 글이다. 서비스가 로그의 error_type에 넣는다.
            error_types[name] = type(exc).__name__
            found, package = [Problem("", f"읽는 중에 오류가 났다 ({error_types[name]})")], None
        problems.extend(PackageProblem(name, p.where, p.reason) for p in found)
        if package is not None:
            packages[name] = package
    return CheckReport(packages=packages, problems=tuple(problems), error_types=error_types)


def load_packages(
    directory: str | os.PathLike[str], *, bindings: Mapping[str, Any] | None = None
) -> dict[str, Package]:
    """서비스가 시작할 때 쓴다. 패키지를 모두 읽어 검사하고 id마다 Package를 돌려준다.

    디렉터리를 읽을 수 없거나 패키지가 하나도 없으면 ContextDirectoryError(config.invalid),
    틀린 패키지가 하나라도 있으면 InvalidPackagesError(context.invalid)다.
    """
    report = check_packages(directory, bindings=bindings)
    if not report.ok:
        raise InvalidPackagesError(report)
    return dict(report.packages)
