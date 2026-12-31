"""게이트웨이의 물음(CheckRequest)에 정책과 계약으로 답한다.

순서는 contracts/gateway/README.md의 "판정의 순서"에 있다. 둘이다.
통제 선언에 없는 도구는 M2의 순서다. 3번까지는 계산하지 않고 통과로 답한다.
통제 선언에 든 도구는 넘기지 않는다. 신원과 접수 키, 허용, 정책, 계약, 판정 기록을 차례로 보고
어느 하나라도 걸리면 스스로 거부한다("정책의 검사와 통제 선언").
"""

import json
import logging
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, NoReturn

import grpc
from aiagenthub_context import Package

from . import clauses, ext_mcp_pb2, ext_mcp_pb2_grpc
from .clauses import Progress, evaluate
from .controls import Control, ControlsError
from .logs import utc_now
from .lookup import Lookup
from .policy import Policy, Question, Verdict
from .record import DecisionLog
from .rules import IDENTITY_PATTERNS, STEP_ID, Claims, ClaimsError, read_claims, valid_identity

logger = logging.getLogger("aiagenthub_contract_check.service")

TOOL_CALL = "tools/call"
# gRPC 오류의 글. 예외의 글이나 부른 쪽이 정한 글을 옮기지 않는다.
REFUSAL = "contract check failed"


class DuplicateKeyError(ValueError):
    """JSON 객체에 같은 키가 두 번 있다."""


@dataclass(frozen=True)
class Contract:
    """도구 하나에 걸린 계약과 그것이 든 패키지."""

    package: Package
    key: str
    body: Mapping[str, Any]


@dataclass(frozen=True)
class Call:
    """4번까지 온 호출. 다섯 값은 형식을 본 것이다."""

    tool: str
    arguments: Mapping[str, Any]
    identity: Mapping[str, str]
    contract: Contract
    # 통제 선언에 든 도구의 호출에만 있다. 접수 키도 형식을 본 것이다.
    control: Control | None = None
    step_id: str | None = None
    # 도구 토큰의 역할과 부서. 실려 오지 않았으면 None이다. 빈 목록과 다르다.
    claims: Claims | None = None


def contracts_by_tool(packages: Mapping[str, Package]) -> dict[str, Contract]:
    """도구의 이름마다 계약. 도구 하나에 계약이 하나임은 패키지의 검사(규칙 7의 나)가 본다."""
    found: dict[str, Contract] = {}
    for package in packages.values():
        for key, body in (package.doc.get("contracts") or {}).items():
            found[body["tool"]] = Contract(package, key, body)
    return found


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise DuplicateKeyError
    return dict(pairs)


def _no_constant(_: str) -> NoReturn:
    raise ValueError("NaN과 Infinity는 JSON이 아니다")


def parse_params(raw: bytes) -> Any:
    """도구 호출의 params를 읽는다. 읽을 수 없으면 ValueError다.

    같은 키가 두 번 든 객체는 어느 깊이에 있든 받지 않는다. 어느 값을 쓰는지가 읽는 쪽마다 달라서,
    검사가 본 값과 실행되는 값이 달라질 수 있다.
    """
    # 바이트를 그대로 주면 json이 UTF-16과 UTF-32도 알아서 읽는다. UTF-8만 받는다.
    # 소수는 실수로 바꾸지 않고 적힌 그대로 읽는다. 0.9999999999999999999를 1로 보지 않는다.
    return json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=_unique,
        parse_constant=_no_constant,
        parse_float=Decimal,
    )


def _call_id(request: ext_mcp_pb2.McpRequest) -> dict[str, str]:
    """로그에 적을 call_id. contract.deferred처럼 형식에 맞을 때만 적는다."""
    try:
        fields = request.metadata_context.fields
        if "call_id" in fields and fields["call_id"].HasField("string_value"):
            value = fields["call_id"].string_value
            if valid_identity("call_id", value):
                return {"call_id": value}
    except Exception:  # noqa: BLE001, S110
        pass
    return {}


def _result(reason: str | None) -> ext_mcp_pb2.McpRequestResult:
    if reason is None:
        return ext_mcp_pb2.McpRequestResult(**{"pass": ext_mcp_pb2.Pass()})
    error = ext_mcp_pb2.AuthorizationError(
        code=ext_mcp_pb2.AuthorizationError.PERMISSION_DENIED, reason=reason
    )
    return ext_mcp_pb2.McpRequestResult(error=error)


class ContractChecker(ext_mcp_pb2_grpc.ExtMcpServicer):
    def __init__(
        self,
        packages: Mapping[str, Package],
        allowed: Mapping[str, frozenset[str]],
        lookup: Lookup,
        decisions: DecisionLog,
        config_unchanged: Callable[[], bool] = lambda: True,
        controls: Mapping[str, Control] | None = None,
        policy: Policy | None = None,
    ) -> None:
        self._contracts = contracts_by_tool(packages)
        self._controls = dict(controls or {})
        # 선언된 도구는 계약이 있어야 한다. 없는 채로 돌면 그 도구가 계약의 검사 없이 지나간다.
        if set(self._controls) - set(self._contracts):
            raise ControlsError("선언된 도구의 계약이 패키지에 없다")
        if self._controls and policy is None:
            raise ControlsError("선언된 도구가 있는데 정책에 물을 길이 없다")
        self._policy = policy
        self._allowed = allowed
        # 게이트웨이의 설정 파일이 시작할 때 읽은 그대로인가(rules.GatewayConfig.unchanged).
        self._config_unchanged = config_unchanged
        self._lookup = lookup
        self._decisions = decisions

    @property
    def tools(self) -> list[str]:
        """계약이 걸린 도구."""
        return sorted(self._contracts)

    @property
    def controlled(self) -> list[str]:
        """통제 선언에 든 도구. 넘기지 않고 정책까지 본다."""
        return sorted(self._controls)

    async def CheckRequest(  # noqa: N802 (gRPC가 정한 이름)
        self, request: ext_mcp_pb2.McpRequest, context: grpc.aio.ServicerContext
    ) -> ext_mcp_pb2.McpRequestResult:
        if request.method == TOOL_CALL and not self._config_unchanged():
            # 게이트웨이는 바뀐 설정 파일의 규칙을 이미 쓰고 있을 수 있다. 여기의 규칙은 옛것이라
            # 3번의 "게이트웨이가 거부할 호출"이 더는 참이 아니다. 계약이 없는 도구의 호출에도
            # 답하지 않는다. 둘을 함께 다시 띄울 때까지 모든 도구 호출이 막힌다.
            logger.error("config.changed", extra=_call_id(request))
            await context.abort(grpc.StatusCode.FAILED_PRECONDITION, REFUSAL)
        try:
            call = self._admit(request)
        except Exception:
            # 1~3번의 오류. 통과로도 판정으로도 답하지 않는다. 게이트웨이가 failClosed로 막는다.
            # 4번에 닿기 전이라 판정 기록을 쓰지 않는다.
            logger.exception("check.failed", extra=_call_id(request))
            await context.abort(grpc.StatusCode.INTERNAL, REFUSAL)
        if call is None:
            return _result(None)
        if isinstance(call, str):
            # 선언된 도구의 신원이나 허용에서 걸렸다. 정책도 계약도 원장도 보지 않았다.
            return _result(call)
        try:
            return _result(await self._decide(call))
        except Exception:
            # 판정 기록을 쓴 뒤에 난 오류. 기록을 한 줄 더 쓰지 않고 gRPC 오류로 답한다.
            # 통과 줄이 이미 남았을 수 있다. 실행됐는지는 감사 기록이 말한다.
            logger.exception("check.failed", extra={"call_id": call.identity["call_id"]})
            await context.abort(grpc.StatusCode.INTERNAL, REFUSAL)

    def _admit(self, request: ext_mcp_pb2.McpRequest) -> Call | str | None:
        """정책이나 조항을 보기 전의 순서. 넘길 호출이면 None, 더 볼 호출이면 Call이다.

        선언된 도구의 호출이 신원이나 허용에서 걸리면 거부의 글을 돌려준다.
        """
        if request.method != TOOL_CALL:
            return None
        if not request.HasField("mcp_request"):
            # 어느 도구인지 알 수 없다. 계약이 없다고 보지 않는다.
            raise ValueError("도구 호출에 params가 없다")
        params = parse_params(request.mcp_request)
        tool = params.get("name") if isinstance(params, dict) else None
        if not isinstance(tool, str):
            # params가 객체가 아니거나 name이 글자열이 아니다. 게이트웨이가 보내는 꼴이 아니다.
            # 모르는 모양을 "계약이 없는 도구"로 읽으면 검사가 조용히 사라진다.
            raise ValueError("도구의 이름을 읽을 수 없다")
        control = self._controls.get(tool)
        if control is not None:
            return self._admit_controlled(request, params, tool, control)
        # 1. 계약이 없는 도구
        contract = self._contracts.get(tool)
        if contract is None:
            return None
        # 2. 다섯 값이 다 있고 형식이 맞는가. 게이트웨이의 require와 같은 정규식으로 본다.
        fields = request.metadata_context.fields
        identity: dict[str, str] = {}
        for key in IDENTITY_PATTERNS:
            value = (
                fields[key].string_value
                if key in fields and fields[key].HasField("string_value")
                else None
            )
            if valid_identity(key, value):
                identity[key] = str(value)
        # 3. 그 에이전트에게 그 도구가 허용돼 있는가. 게이트웨이와 같은 파일에서 읽은 규칙이다.
        allowed = len(identity) == len(IDENTITY_PATTERNS) and tool in self._allowed.get(
            identity["agent"], frozenset()
        )
        if not allowed:
            # 게이트웨이의 require나 allow가 거부할 호출이다. 계산하지 않고 원장에 묻지 않는다.
            # call_id는 형식에 맞을 때만 적는다. 부른 쪽이 정한 글을 그대로 옮기지 않는다.
            extra = {"tool": tool}
            if "call_id" in identity:
                extra["call_id"] = identity["call_id"]
            logger.info("contract.deferred", extra=extra)
            return None
        arguments = params.get("arguments")
        # 입력이 객체가 아니면 조항이 가리키는 항목이 모두 없는 것이다(invalid_argument).
        return Call(tool, arguments if isinstance(arguments, dict) else {}, identity, contract)

    def _admit_controlled(
        self,
        request: ext_mcp_pb2.McpRequest,
        params: Mapping[str, Any],
        tool: str,
        control: Control,
    ) -> Call | str:
        """선언된 도구의 1번과 2번. 통과로 넘기지 않는다. 걸리면 거부의 글이다."""
        fields = request.metadata_context.fields
        values: dict[str, str] = {}
        # 글자열 하나일 때만 값이다. 헤더가 둘 온 호출의 값은 목록이라 형식이 틀린 것이다.
        for key in (*IDENTITY_PATTERNS, STEP_ID):
            value = (
                fields[key].string_value
                if key in fields and fields[key].HasField("string_value")
                else None
            )
            if valid_identity(key, value):
                values[key] = str(value)
        # call_id는 형식에 맞을 때만 적는다. 부른 쪽이 정한 글을 그대로 옮기지 않는다.
        extra = {"tool": tool} | ({"call_id": values["call_id"]} if "call_id" in values else {})
        # 1. 신원의 다섯 값과 접수 키가 있고 형식이 맞는가. 역할과 부서는 둘 다 없거나,
        # 둘 다 있고 형식이 맞아야 한다. 게이트웨이는 두 값의 형식을 보지 않는다.
        claims: Claims | None = None
        malformed = len(values) != len(IDENTITY_PATTERNS) + 1
        try:
            claims = read_claims(fields)
        except ClaimsError:
            malformed = True
        if malformed:
            logger.warning("control.denied", extra=extra | {"reason": "identity"})
            return "control_denied identity"
        # 2. 그 에이전트에게 그 도구가 허용돼 있는가. 게이트웨이가 거부하리라고 미루지 않는다.
        if tool not in self._allowed.get(values["agent"], frozenset()):
            logger.warning("control.denied", extra=extra | {"reason": "not_allowed"})
            return "control_denied not_allowed"
        step_id = values.pop(STEP_ID)
        arguments = params.get("arguments")
        # 입력이 객체가 아니면 항목이 모두 없는 것이다. 정책에도 계약에도 같은 빈 객체를 준다.
        return Call(
            tool,
            arguments if isinstance(arguments, dict) else {},
            values,
            self._contracts[tool],
            control,
            step_id,
            claims,
        )

    async def _decide(self, call: Call) -> str | None:
        """정책과 조항을 본다. 판정 기록을 쓰고 거부의 글을 돌려준다. 통과면 None이다."""
        package = call.contract.package
        stamp = f"{package.id}@{package.version}"
        progress = Progress()
        # 판정 하나 전체의 제한. 정책을 기다린 시간도 여기에 든다.
        deadline = time.monotonic() + clauses.DECISION_SECONDS
        verdict: Verdict | None = None
        try:
            if call.control is not None and self._policy is not None:
                # 3. 정책이 계약보다 먼저다. 거부되면 계약을 계산하지 않고 원장에 묻지 않는다.
                # 정책에는 한 번 읽은 입력을 준다. 조항이 보는 것과 같은 값이다.
                verdict = await self._policy(
                    Question(
                        call.control.policy,
                        call.identity["user"],
                        call.identity["agent"],
                        call.tool,
                        call.arguments,
                        call.claims,
                    )
                )
                if verdict.outcome == "unchecked":
                    fields = self._log_fields(call) | {"reason": verdict.reason}
                    if verdict.detail is not None:
                        fields["detail"] = verdict.detail
                    logger.warning("policy.unchecked", extra=fields)
                    answer = f"policy_unchecked {verdict.reason}"
                    return self._finish(call, progress, "unchecked", answer, policy=verdict)
                if verdict.outcome != "allow":
                    answer = f"policy_denied {verdict.reason}"
                    return self._finish(call, progress, "denied", answer, policy=verdict)
            await evaluate(
                package,
                call.contract.key,
                call.contract.body,
                call.arguments,
                self._lookup,
                progress,
                deadline,
            )
        except Exception:
            # 예상하지 못한 오류. 조항 없는 판정 기록을 남기고 실행하지 않는다.
            logger.exception("contract.failed", extra=self._log_fields(call))
            return self._finish(
                call, progress, "unchecked", "contract_unchecked internal_error", True, verdict
            )
        if progress.lookup_error is not None:
            # 왜 묻지 못했는지. 예외의 종류만 적는다.
            fields = self._log_fields(call) | {"error_type": progress.lookup_error}
            logger.warning("contract.lookup_failed", extra=fields)
        last = progress.clauses[-1]
        if last.result == "pass":
            return self._finish(call, progress, "pass", None, policy=verdict)
        if last.result == "violated":
            answer = f"contract_violation {last.ref} {stamp}"
            return self._finish(call, progress, "violation", answer, policy=verdict)
        answer = f"contract_unchecked {last.reason} {last.ref} {stamp}"
        return self._finish(call, progress, "unchecked", answer, policy=verdict)

    def _finish(
        self,
        call: Call,
        progress: Progress,
        outcome: str,
        answer: str | None,
        failed: bool = False,
        policy: Verdict | None = None,
    ) -> str | None:
        package = call.contract.package
        record: dict[str, Any] = {
            "time": utc_now(),
            "call_id": call.identity["call_id"],
            "tool": call.tool,
            "agent": call.identity["agent"],
            "user": call.identity["user"],
            "session_id": call.identity["session_id"],
            "run_id": call.identity["run_id"],
            "outcome": outcome,
            "package": package.id,
            "version": package.version,
            # 오류가 나기 전에 본 조항은 적지 않는다. 끝까지 보지 못한 판정의 일부다.
            "clauses": [] if failed else [clause.as_record() for clause in progress.clauses],
            "lookups": progress.lookups,
        }
        if failed:
            record["reason"] = "internal_error"
        if call.step_id is not None:
            record["step_id"] = call.step_id
        if policy is not None:
            record["policy"] = policy.record()
        try:
            self._decisions.write(record)
        except Exception:
            # 기록을 남기지 못한 호출은 통과였어도 실행하지 않는다.
            logger.exception("contract.record_failed", extra=self._log_fields(call))
            logger.info(
                "contract.checked", extra={**self._log_fields(call), "outcome": "unchecked"}
            )
            return "contract_unchecked record_failed"
        logger.info("contract.checked", extra={**self._log_fields(call), "outcome": outcome})
        return answer

    @staticmethod
    def _log_fields(call: Call) -> dict[str, str]:
        return {
            "call_id": call.identity["call_id"],
            "tool": call.tool,
            "session_id": call.identity["session_id"],
            "run_id": call.identity["run_id"],
        }
