"""컨텍스트 패키지를 읽고, 판을 남기고, 도구 결과의 판을 견준다.

약속은 contracts/harness/README.md의 "컨텍스트 패키지"와 contracts/context/README.md에 있다.
패키지는 시작할 때 한 번 읽는다. 도는 동안에는 다시 읽지 않는다.
"""

import json
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from aiagenthub_context import (
    ContextDirectoryError,
    InvalidPackagesError,
    Package,
    Selection,
    asked_metrics,
    conversation_scope,
    load_packages,
    metric_arguments,
    select,
    tool_outputs,
    transfer_arguments,
)
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg_pool import AsyncConnectionPool

from aiagenthub_harness.settings import CONTEXT_PACKAGES_DIR
from aiagenthub_harness.telemetry import to_json

logger = logging.getLogger(__name__)

# 모델에게 돌려주는 고정 문구. 버린 결과의 내용은 넣지 않는다.
CONTEXT_MISMATCH = (
    "도구가 다른 판의 용어 정의로 계산해 결과를 버렸다. "
    "결과를 받지 못했으므로 자료가 있는지 없는지 알 수 없다."
)

# 사용자가 묻지 않은 지표의 조회를 막았을 때 모델에게 돌려주는 고정 문구. 지표의 이름은 넣지 않는다.
NOT_ASKED = (
    "사용자가 묻지 않은 지표를 조회하려 해서 도구를 부르지 않았다. "
    "지표는 사용자가 쓴 말 그대로 넘겨 조회한다. "
    "사용자가 쓴 말이 용어 정의에 없으면 다른 지표로 바꾸지 않고, "
    "그 말이 정의되어 있지 않다고 답한다."
)
# 물은 지표를 주지 않는 도구의 호출을 막았을 때 모델에게 돌려주는 고정 문구(ADR-T079-01).
# 도구와 지표의 이름은 넣지 않는다.
NOT_PROVIDED = (
    "이 도구는 사용자가 물은 지표를 주지 않아서 부르지 않았다. "
    "지표의 이름을 받는 조회 도구에 사용자가 쓴 말 그대로 넘겨 조회한다. "
    "이 도구가 주는 다른 지표의 값으로 대신 답하지 않는다."
)
# 지표의 이름을 받는 도구와 그 입력의 항목, 도구마다 주는 지표(contracts/context/bindings.json).
# 도구의 이름을 코드에 적지 않는다.
_METRIC_ARGUMENTS = metric_arguments()
_TOOL_OUTPUTS = tool_outputs()
# 보내는 부서와 받는 부서를 받는 도구와 두 입력의 항목. 조회 조건의 글에만 쓴다(ADR-T114-01).
_TRANSFER_ARGUMENTS = transfer_arguments()

# 스키마가 search_path에 없으므로(체크포인터의 접속이다) 표의 이름을 다 적는다.
_RECORD = """
    INSERT INTO app.context_packages (version, package_id, content)
    VALUES (%s, %s, %s)
    ON CONFLICT (version) DO NOTHING
"""
_REREAD = "SELECT package_id, content FROM app.context_packages WHERE version = %s"


class ContextStartupError(Exception):
    """패키지를 읽지 못했거나 판을 남기지 못해 시작하지 못한다. 글에 패키지의 내용을 넣지 않는다."""


@dataclass(frozen=True)
class AgentContext:
    """에이전트 정의의 context. package는 시작할 때 읽은 것이다."""

    package: Package
    always: tuple[str, ...]

    def select(self, user_messages: list[str]) -> Selection:
        return select(self.package, self.always, user_messages)

    def scope(self, user_messages: list[str], agent_tools: Collection[str] = ()) -> str:
        """대화의 조회 조건. 붙이지 않을 때는 빈 글이다.

        에이전트의 도구 목록(agent_tools)에 두 부서를 받는 도구가 있을 때만 전용 신청의 부서를
        적는 줄이 붙을 수 있다. 그런 도구가 여럿이면 이름의 순서로 첫 것의 입력 이름을 적는다.
        모델에게 주는 글일 뿐이다. 도구의 입력을 견주거나 막지 않는다.
        """
        tools = sorted(name for name in agent_tools if name in _TRANSFER_ARGUMENTS)
        transfer = _TRANSFER_ARGUMENTS[tools[0]] if tools else None
        return conversation_scope(self.package, user_messages, transfer)

    def asks_for(self, tool: str, arguments: Any, user_messages: list[str]) -> bool:
        """이 도구 호출이 넘긴 지표가 사용자가 물은 지표인가(계약의 "컨텍스트 패키지" 6번).

        지표의 이름을 받지 않는 도구, 글자열이 아닌 값, 패키지로 풀리지 않는 값은 견주지
        않는다. 그대로 보내면 도구가 undefined나 입력 오류로 답한다. 견주는 것은 말이 아니라
        풀린 지표다. 권한 통제가 아니다. 무엇을 불러도 되는지는 도구 경계가 정한다.
        """
        argument = _METRIC_ARGUMENTS.get(tool)
        if argument is None or not isinstance(arguments, Mapping):
            return True
        value = arguments.get(argument)
        if not isinstance(value, str):
            return True
        resolved = self.package.resolve_metric(value)
        if resolved is None:
            return True
        return resolved.ref in asked_metrics(self.package, user_messages)

    def provides(self, tool: str, agent_tools: Collection[str], user_messages: list[str]) -> bool:
        """이 도구가 사용자가 물은 지표를 모두 주는가(계약의 "컨텍스트 패키지" 8번).

        주는 지표가 적혀 있지 않은 도구는 견주지 않는다. 물은 지표가 없어도, 에이전트의 도구
        목록(agent_tools)에 지표의 이름을 받는 도구가 없어도 견주지 않는다. 막아도 갈 곳이
        없다. 도구의 입력은 보지 않는다. 권한 통제가 아니다.
        """
        provided = _TOOL_OUTPUTS.get(tool)
        if provided is None or not any(name in _METRIC_ARGUMENTS for name in agent_tools):
            return True
        return asked_metrics(self.package, user_messages) <= provided

    def attributes(self) -> dict[str, str]:
        """세 스팬 모두에 넣는 패키지의 id와 판."""
        return {
            "aiagenthub.context.package": self.package.id,
            "aiagenthub.context.version": self.package.version,
            "langfuse.observation.metadata.context_package": self.package.id,
            "langfuse.observation.metadata.context_version": self.package.version,
        }


def definition_attributes(stamps: tuple[str, ...]) -> dict[str, str]:
    """정의의 목록. stamps는 하네스가 읽은 패키지에서 계산한 <id>@<해시>여야 한다."""
    attributes = {
        "aiagenthub.context.definitions": to_json(list(stamps)),
        "langfuse.observation.metadata.context_definitions": ",".join(stamps),
    }
    for stamp in stamps:
        ref, _, digest = stamp.partition("@")
        key = f"langfuse.observation.metadata.context_def_{ref.replace('.', '_')}"
        attributes[key] = digest
    return attributes


def load_context(directory: Path) -> dict[str, Package]:
    """디렉터리의 패키지를 모두 읽어 검사한다. 틀린 곳의 내용은 로그에 넣지 않는다."""
    try:
        packages = load_packages(directory)
    except ContextDirectoryError:
        failure = "패키지의 디렉터리를 읽을 수 없거나 패키지가 없다"
        logger.error("config.invalid", extra={"variable": CONTEXT_PACKAGES_DIR})
    except InvalidPackagesError as error:
        failure = "틀린 패키지가 있다"
        for fields in error.report.invalid_fields():
            logger.error("context.invalid", extra=fields)
    else:
        for package in packages.values():
            fields = {"package": package.id, "version": package.version}
            logger.info("context.loaded", extra=fields)
        return packages
    # 원래 예외의 글에는 경로가 있다. 따라가지 않게 except 블록 밖에서 새로 낸다.
    raise ContextStartupError(failure)


async def record_packages(
    pool: AsyncConnectionPool[AsyncConnection[DictRow]], packages: Mapping[str, Package]
) -> None:
    """읽은 패키지마다 판을 남기고, 그 줄을 다시 읽어 자기 내용과 견준다(ADR-T057-01).

    그 판의 자리에 다른 내용이 먼저 들어가 있으면 넣는 명령은 오류 없이 지나간다. 다시 읽어야
    "이 프로세스가 도는 판의 내용이 표에 있다"가 참이 된다. 남기지 못하거나 읽지 못하면 DB의
    예외가 그대로 나가고 시작하지 못한다.
    """
    mismatched = False
    async with pool.connection() as connection:
        for package in packages.values():
            await connection.execute(_RECORD, (package.version, package.id, package.content))
            cursor = await connection.execute(_REREAD, (package.version,))
            row = await cursor.fetchone()
            if row is None:
                raise ContextStartupError("남긴 판의 줄이 없다")
            if (row["package_id"], row["content"]) != (package.id, package.content):
                # 표에 있던 내용은 넣은 쪽이 정한 글이다. 로그에 넣지 않는다.
                fields = {"package": package.id, "version": package.version}
                logger.error("context.record_mismatch", extra=fields)
                mismatched = True
    if mismatched:
        raise ContextStartupError("판의 자리에 다른 내용이 있다")


@dataclass(frozen=True)
class CheckedResult:
    """판을 견준 도구 결과. attributes는 도구 호출의 스팬에 옮겨 적을 것이다."""

    matches: bool
    attributes: dict[str, str]


_UNCHECKED = CheckedResult(matches=True, attributes={})
_MISMATCH = CheckedResult(matches=False, attributes={})


def check_result(context: AgentContext, result: str) -> CheckedResult:
    """도구 결과의 판과 정의를 하네스가 읽은 패키지와 견준다.

    결과의 글이 JSON 객체이고 맨 위에 context가 있을 때만 본다. 도구 결과는 믿지 않는
    입력이다. 꼴이 틀린 것도 어긋난 것으로 본다.
    """
    try:
        data = json.loads(result)
    except (ValueError, RecursionError):
        return _UNCHECKED
    if not isinstance(data, dict) or "context" not in data:
        return _UNCHECKED
    package = context.package
    used = data["context"]
    if not isinstance(used, dict):
        return _MISMATCH
    if (used.get("package"), used.get("version")) != (package.id, package.version):
        return _MISMATCH
    attributes: dict[str, str] = {}
    if "definitions" in data:
        stamps = data["definitions"]
        if not isinstance(stamps, list) or not all(_is_ours(package, stamp) for stamp in stamps):
            return _MISMATCH
        attributes |= definition_attributes(tuple(stamps))
    resolved = {name: data[name] for name in ("metric", "scope") if name in data}
    if resolved:
        attributes["aiagenthub.context.resolved"] = to_json(resolved)
    return CheckedResult(matches=True, attributes=attributes)


def _is_ours(package: Package, stamp: Any) -> bool:
    """하네스가 읽은 패키지에서 계산한 <id>@<해시>와 글자까지 같은가."""
    if not isinstance(stamp, str):
        return False
    ref = stamp.partition("@")[0]
    # 조항은 계산에 쓰는 정의가 아니고, 스팬의 속성에도 조항의 자리가 없다.
    if ref.startswith("contract.") or not package.has(ref):
        return False
    return package.stamp(ref) == stamp
