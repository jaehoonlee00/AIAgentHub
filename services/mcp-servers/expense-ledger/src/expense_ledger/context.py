"""시작할 때 컨텍스트 패키지를 읽는다(contracts/context/README.md의 "읽는 때").

디렉터리의 패키지를 모두 읽어 검사하고 CONTEXT_PACKAGE의 것을 계산에 쓴다.
도는 동안에는 다시 읽지 않는다.
"""

import logging
from typing import Protocol

from aiagenthub_context import (
    ContextDirectoryError,
    InvalidPackagesError,
    Package,
    default_bindings,
    load_packages,
    tool_output_metrics,
)

from expense_ledger.config import ConfigError

logger = logging.getLogger("expense_ledger.context")

BINDINGS = default_bindings()
SERVER = "expense-ledger"
# 이 서버가 읽는 자료의 이름. 이름마다의 SQL은 ledger.py에 있다.
SOURCES = frozenset(name for name, body in BINDINGS["sources"].items() if body["server"] == SERVER)
# 도구의 출력 항목마다 그 값이 따르는 지표의 키
TOOL_OUTPUTS: dict[str, dict[str, str]] = BINDINGS["tool_outputs"]


class PackageSettings(Protocol):
    """패키지를 고르는 두 값. 원장 MCP 서버와 실행 서비스의 설정이 함께 갖는다."""

    @property
    def context_packages_dir(self) -> str: ...
    @property
    def context_package(self) -> str: ...


class ContextError(Exception):
    """패키지가 틀려 뜨지 않는다. 로그(context.invalid)는 이미 남겼다."""


def load(settings: PackageSettings) -> Package:
    """계산에 쓸 패키지. 읽지 못하면 로그를 남기고 ConfigError나 ContextError를 낸다."""
    try:
        packages = load_packages(settings.context_packages_dir, bindings=BINDINGS)
    except ContextDirectoryError:
        raise ConfigError(["CONTEXT_PACKAGES_DIR"]) from None
    except InvalidPackagesError as error:
        # 틀린 곳의 내용은 패키지의 글이라 적지 않는다. 검사 명령으로 본다.
        # 읽다 예상 밖의 예외가 난 패키지에는 그 종류(error_type)가 함께 온다.
        for fields in error.report.invalid_fields():
            logger.error("context.invalid", extra=fields)
        raise ContextError from None
    package = packages.get(settings.context_package)
    if package is None:
        raise ConfigError(["CONTEXT_PACKAGE"])
    if problems := unusable(package):
        logger.error("context.invalid", extra={"package": package.id, "problems": problems})
        raise ContextError
    for loaded in packages.values():
        logger.info("context.loaded", extra={"package": loaded.id, "version": loaded.version})
    return package


def unusable(package: Package) -> int:
    """이 서버가 그 패키지로 계산하지 못하는 곳의 수.

    - 도구의 출력이 따르는 지표가 빠졌다(규칙 8의 뒷부분).
    - 그 지표의 단위가 원이 아니다. 도구의 출력은 원 단위 정수다.
    - 기초 지표가 다른 서버의 자료를 가리킨다.
    """
    metrics = package.metric_keys()
    problems = 0
    for key in tool_output_metrics(BINDINGS):
        if key not in metrics or package.metric_unit(key) != "krw":
            problems += 1
    for key in metrics:
        if package.is_base(key) and package.metric(key)["source"] not in SOURCES:
            problems += 1
    return problems
