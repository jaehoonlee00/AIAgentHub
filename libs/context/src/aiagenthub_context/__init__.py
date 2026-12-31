"""컨텍스트 패키지의 라이브러리. 약속은 contracts/context/에 있다.

하네스, 원장 MCP 서버, 검사 서비스, 검사 명령이 함께 쓴다. 파일만 읽는다.
DB, 네트워크, 모델을 부르지 않는다.
"""

from .canonical import canonical_json, definition_hash, package_version
from .formula import Formula, FormulaError
from .formula import parse as parse_formula
from .loader import (
    CheckReport,
    ContextDirectoryError,
    InvalidPackagesError,
    PackageProblem,
    check_packages,
    load_packages,
    load_tools,
)
from .mentions import Mention, YearWord, mentioned_refs, mentions, year_words
from .names import normalize
from .package import (
    MetricMatch,
    MetricValue,
    Package,
    PeriodMatch,
    RelativeYear,
    ScopeMatch,
    TransferArguments,
    TransferWords,
)
from .scope import SCOPE_HEADING, conversation_scope
from .select import (
    Selection,
    UnknownDefinitionError,
    asked_metrics,
    asked_words,
    render,
    render_line,
    select,
    select_refs,
)
from .validate import (
    Problem,
    default_bindings,
    metric_arguments,
    package_schema,
    tool_output_metrics,
    tool_outputs,
    transfer_arguments,
    validate_document,
)

__all__ = [
    "mentions",
    "mentioned_refs",
    "conversation_scope",
    "asked_words",
    "asked_metrics",
    "SCOPE_HEADING",
    "Mention",
    "RelativeYear",
    "YearWord",
    "year_words",
    "CheckReport",
    "ContextDirectoryError",
    "Formula",
    "FormulaError",
    "InvalidPackagesError",
    "MetricMatch",
    "MetricValue",
    "Package",
    "PackageProblem",
    "PeriodMatch",
    "Problem",
    "ScopeMatch",
    "Selection",
    "UnknownDefinitionError",
    "canonical_json",
    "check_packages",
    "default_bindings",
    "definition_hash",
    "load_packages",
    "load_tools",
    "normalize",
    "package_schema",
    "package_version",
    "parse_formula",
    "render",
    "render_line",
    "select",
    "select_refs",
    "metric_arguments",
    "tool_output_metrics",
    "tool_outputs",
    "transfer_arguments",
    "TransferArguments",
    "TransferWords",
    "validate_document",
]
