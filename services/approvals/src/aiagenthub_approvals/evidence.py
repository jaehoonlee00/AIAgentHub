"""기록 파일의 한 줄을 읽는다. 줄은 믿지 않는 입력이다.

판정 기록(contracts/gateway/contract-decision.schema.json), 감사 기록(audit-record.schema.json),
승인 창구의 기록(contracts/approvals/approval-record.schema.json)의 형식을 pydantic으로 옮겼다.
맞지 않는 줄은 None이다. 계약의 스키마와 같은지는 tests/test_evidence.py가 견준다.
"""

import json
import re
from collections.abc import Callable
from datetime import datetime
from typing import Annotated, Any, ClassVar, Literal, NoReturn, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    model_validator,
)

from .ledger import IDENTIFIER, REQUEST_ID, uuid_text

MAX_CLAUSES = 50  # 답(openapi.yaml의 Trail)에 실을 수 있는 조항의 수
_RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})"
)


def _time(value: str) -> str:
    if not _RFC3339.fullmatch(value):
        raise ValueError("시각의 형식이 아니다")
    datetime.fromisoformat(value)
    return value


_Time = Annotated[str, AfterValidator(_time)]
_Uuid = Annotated[str, AfterValidator(uuid_text)]
_Name = Annotated[str, StringConstraints(pattern=IDENTIFIER)]
_Hash = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class _Line(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    nullable: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def _without_nulls(cls, value: Any) -> Any:
        # 없어도 되는 항목의 기본값이 None이다. 계약은 null이 적힌 것과 없는 것을 가린다.
        if isinstance(value, dict):
            for key, item in value.items():
                if item is None and key not in cls.nullable:
                    raise ValueError("null을 받지 않는 항목이다")
        return value


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("항목끼리 맞지 않는다")


class DecisionPolicy(_Line):
    outcome: Literal["allow", "deny", "unchecked"]
    reason: (
        Literal[
            "not_requester",
            "over_limit",
            "not_permitted",
            "policy_unavailable",
            "policy_timeout",
            "policy_invalid",
        ]
        | None
    ) = None
    data_version: _Hash | None = None

    @model_validator(mode="after")
    def _agrees(self) -> Self:
        _require((self.reason is None) == (self.outcome == "allow"))
        _require((self.data_version is None) == (self.outcome == "unchecked"))
        if self.reason is not None:
            _require(self.reason.startswith("policy_") == (self.outcome == "unchecked"))
        return self


class Clause(_Line):
    ref: Annotated[
        str,
        StringConstraints(
            pattern=r"^contract\.[a-z][a-z0-9_]{0,39}\.[a-z][a-z0-9_]{0,39}@[0-9a-f]{12}$"
        ),
    ]
    result: Literal["pass", "violated", "unchecked"]
    reason: (
        Literal[
            "not_defined",
            "same_value",
            "below",
            "no_cell",
            "undefined_name",
            "invalid_argument",
            "lookup_failed",
            "lookup_timeout",
            "version_mismatch",
        ]
        | None
    ) = None
    observed: int | None = None

    @model_validator(mode="after")
    def _agrees(self) -> Self:
        _require((self.reason is None) == (self.result == "pass"))
        return self


class Decision(_Line):
    """판정 기록의 한 줄."""

    time: _Time
    call_id: _Uuid
    tool: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,64}$")]
    agent: _Name
    user: _Name
    session_id: _Uuid
    run_id: _Uuid
    step_id: _Uuid | None = None
    outcome: Literal["pass", "violation", "unchecked", "denied"]
    policy: DecisionPolicy | None = None
    reason: Literal["internal_error"] | None = None
    package: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
    version: _Hash
    # 계약에는 수의 상한이 없다. 답에 다 싣지 못하는 줄은 잘라 보여 주지 않고 받지 않는다.
    clauses: Annotated[list[Clause], Field(max_length=MAX_CLAUSES)]
    lookups: Annotated[int, Field(ge=0)]

    @model_validator(mode="after")
    def _agrees(self) -> Self:
        if self.reason is not None:
            _require(self.outcome == "unchecked" and not self.clauses)
        judged = None if self.policy is None else self.policy.outcome
        _require((self.outcome == "denied") == (judged == "deny"))
        if judged == "unchecked":
            _require(self.outcome == "unchecked")
        if judged in ("deny", "unchecked"):
            _require(not self.clauses and self.lookups == 0)
        return self


_Repeated = Annotated[list[str], Field(min_length=2)]


class ToolCall(_Line):
    """감사 기록 가운데 도구 호출의 한 줄. 모르는 필드가 더 있어도 된다.

    신원의 다섯 값이 다 있는 줄만 받는다. 신청 줄과 이을 수 있는 것은 그것뿐이다.
    """

    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    time: _Time
    scope: Literal["request"]
    trace_id: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | None = Field(
        default=None, alias="trace.id"
    )
    http_status: int | None = Field(default=None, alias="http.status")
    duration: str | None = None
    reason: str | None = None
    error: str | None = None
    user: str = Field(alias="audit.user")
    agent: str = Field(alias="audit.agent")
    session_id: str = Field(alias="audit.session_id")
    run_id: str = Field(alias="audit.run_id")
    call_id: Annotated[
        str, StringConstraints(pattern=r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")
    ] = Field(alias="audit.call_id")
    step_id: str | _Repeated | None = Field(default=None, alias="audit.step_id")
    method: Literal["tools/call"] = Field(alias="audit.method")
    tool: str = Field(alias="audit.tool")
    arguments: dict[str, Any] = Field(alias="audit.arguments")
    is_error: bool | None = Field(default=None, alias="audit.is_error")

    @model_validator(mode="before")
    @classmethod
    def _without_nulls(cls, value: Any) -> Any:
        # 모르는 필드의 null은 계약에 어긋나지 않는다. 아는 필드만 본다.
        if isinstance(value, dict):
            known = {field.alias or name for name, field in cls.model_fields.items()}
            if any(value[key] is None for key in known & value.keys()):
                raise ValueError("null을 받지 않는 항목이다")
        return value

    def read(self) -> tuple[bool, Literal["success", "failure", "not_executed", "unknown"]]:
        """(허용, 결과). contracts/gateway/README.md의 "감사 기록"의 읽기 표를 위에서부터 본다."""
        if self.reason in ("JwtAuth", "Authorization", "RateLimit"):
            return False, "not_executed"
        if self.error is not None and self.error.startswith("mcp: mcpGuardrails rejected:"):
            return False, "not_executed"
        if self.reason == "DownstreamDisconnect":
            return True, "unknown"
        if self.reason is not None or self.is_error is True:
            return True, "failure"
        return True, "success" if self.is_error is False else "unknown"


class AttemptPolicy(_Line):
    outcome: Literal["allow", "deny", "unchecked"]
    reason: (
        Literal[
            "not_budget_owner",
            "self_approval",
            "not_permitted",
            "policy_unavailable",
            "policy_timeout",
            "policy_invalid",
        ]
        | None
    ) = None
    data_version: _Hash | None = None

    @model_validator(mode="after")
    def _agrees(self) -> Self:
        _require((self.reason is None) == (self.outcome == "allow"))
        _require(self.outcome != "allow" or self.data_version is not None)
        return self


class _Approval(_Line):
    time: _Time
    decision_id: _Uuid
    request_id: Annotated[str, StringConstraints(pattern=f"^{REQUEST_ID.pattern}$")]
    action: Literal["approve", "reject"]
    user: _Name


class Attempt(_Approval):
    """승인 창구의 기록의 시도."""

    kind: Literal["attempt"]
    policy: AttemptPolicy


class Result(_Approval):
    """승인 창구의 기록의 결과."""

    nullable = frozenset({"applied"})

    kind: Literal["result"]
    status: Literal["pending", "approved", "rejected", "executed", "failed", "unknown"]
    applied: bool | None
    conflict: bool = False


_APPROVAL: TypeAdapter[Attempt | Result] = TypeAdapter(
    Annotated[Attempt | Result, Field(discriminator="kind")]
)


def read_decision(line: bytes) -> Decision | None:
    return _read(Decision.model_validate, line)


def read_tool_call(line: bytes) -> ToolCall | None:
    return _read(ToolCall.model_validate, line)


def read_approval(line: bytes) -> Attempt | Result | None:
    return _read(_APPROVAL.validate_python, line)


def _refuse(constant: str) -> NoReturn:
    raise ValueError("JSON에 없는 수다")


def _read[T](form: Callable[[Any], T], line: bytes) -> T | None:
    try:
        return form(json.loads(line.decode("utf-8"), parse_constant=_refuse))
    except (ValidationError, ValueError, RecursionError):
        return None
