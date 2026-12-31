"""패키지 하나의 검사. 규칙의 번호는 contracts/context/README.md의 "검사"를 따른다.

검사 명령과 서비스의 시작이 같은 이 코드를 쓴다. 도구 파일을 보는 규칙 7의 (가)만
tools를 주었을 때(검사 명령) 본다.
"""

import json
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match
from jsonschema.protocols import Validator

from . import formula as formula_mod
from .names import QUARTER_NAMES, normalize
from .package import DIMENSIONS, TransferArguments, names_of
from .yamlio import BAD_CHARACTERS_NOTE, bad_characters

type Tools = Mapping[str, frozenset[str]]
"""도구의 이름마다 그 inputSchema에 있는 항목의 이름."""

MAX_REASON = 300
_REF_SECTIONS = {
    "dimension": "dimensions",
    "group": "groups",
    "period": "periods",
    "metric": "metrics",
    "term": "terms",
    "concept": "concepts",
}


@dataclass(frozen=True)
class Problem:
    """틀린 곳 하나. where는 package.yaml 안의 자리, reason은 이유다."""

    where: str
    reason: str


def _resource(name: str) -> Any:
    text = resources.files(__package__).joinpath(name).read_text(encoding="utf-8")
    return json.loads(text)


@cache
def package_schema() -> dict[str, Any]:
    """contracts/context/package.schema.json의 사본. 시험이 계약과 같은지 본다."""
    return _resource("package.schema.json")


@cache
def default_bindings() -> dict[str, Any]:
    """contracts/context/bindings.json의 사본. 시험이 계약과 같은지 본다."""
    return _resource("bindings.json")


@cache
def _validator() -> Validator:
    return Draft202012Validator(package_schema())


def _where(error: ValidationError) -> str:
    out = ""
    for part in error.absolute_path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "맨 위"


def _short(message: str) -> str:
    """jsonschema의 오류 글은 값 전체를 싣는다. 검사 명령의 출력이 넘치지 않게 자른다."""
    return message if len(message) <= MAX_REASON else f"{message[:MAX_REASON]}…(줄임)"


def _branch_errors(error: ValidationError) -> list[ValidationError]:
    """oneOf에서 걸린 오류를, 종류(kind, check)가 맞는 갈래의 오류로 바꾼다.

    지표와 조항은 종류에 따라 갈래가 갈린다. 종류가 다른 갈래의 이유("'derived'여야 한다")를
    내면 어디가 틀렸는지 읽히지 않는다.
    """
    if error.validator != "oneOf" or not error.context:
        return [error]
    branches: dict[object, list[ValidationError]] = {}
    for sub in error.context:
        branches.setdefault(sub.relative_schema_path[0], []).append(sub)
    matching = [
        subs for subs in branches.values() if not any(sub.validator == "const" for sub in subs)
    ]
    if len(matching) != 1:
        return [best_match(iter([error])) or error]
    return matching[0]


def _schema_problems(doc: Any) -> list[Problem]:
    if not isinstance(doc, dict):
        # 값을 싣지 않는다. package.yaml이 다른 파일을 가리키는 심볼릭 링크이고 그 파일이
        # 객체가 아닌 글로 읽히면, 오류의 글에 그 파일의 앞부분이 실려 CI의 로그에 나온다.
        return [Problem("맨 위", "형식에 맞지 않는다: 맨 위의 값이 객체가 아니다")]
    problems = []
    errors = sorted(_validator().iter_errors(doc), key=lambda e: list(map(str, e.absolute_path)))
    for error in errors:
        for found in _branch_errors(error):
            problems.append(Problem(_where(found), f"형식에 맞지 않는다: {_short(found.message)}"))
    return problems


def _one_text(value: str, where: str, what: str, out: list[Problem]) -> None:
    bad = bad_characters(value)
    if bad:
        out.append(
            Problem(
                where, f"{what}에 보이지 않는 글자가 있다({BAD_CHARACTERS_NOTE}): {', '.join(bad)}"
            )
        )
    if not unicodedata.is_normalized("NFC", value):
        out.append(Problem(where, f"{what}이 유니코드 NFC가 아니다"))


def _text_problems(value: Any, where: str, out: list[Problem]) -> None:
    """규칙 1의 글자와 NFC. yamlio가 읽을 때도 보지만, 읽은 값을 직접 받은 때에도 막는다."""
    if isinstance(value, str):
        _one_text(value, where or "맨 위", "글", out)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _text_problems(item, f"{where}[{index}]", out)
    elif isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str):
                found = len(out)
                _one_text(key, f"{where or '맨 위'}의 키", "키", out)
                if len(out) > found:
                    continue  # 틀린 키는 자리의 이름으로 쓰지 않는다
            _text_problems(item, f"{where}.{key}" if where else str(key), out)


class _NameSpace:
    """이름이 겹치는지 보는 한 무리(규칙 6)."""

    def __init__(self, out: list[Problem]) -> None:
        self.out = out
        self.owners: dict[str, str] = {}

    def add(self, name: str, owner: str, where: str) -> None:
        other = self.owners.setdefault(name, owner)
        if other != owner:
            self.out.append(Problem(where, f"이름 '{name}'이(가) {other}와(과) 겹친다"))

    def add_definition(self, section: str, key: str, body: Mapping[str, Any]) -> None:
        owner = f"{section}.{key}"
        for name in names_of(key, body):
            self.add(name, owner, owner)


def _check_names(doc: Mapping[str, Any], out: list[Problem]) -> None:
    groups = doc.get("groups") or {}
    terms = doc.get("terms") or {}
    metric_space = _NameSpace(out)
    for key, body in doc["metrics"].items():
        metric_space.add_definition("metrics", key, body)
    for key, body in terms.items():
        if "metric" in body:
            metric_space.add_definition("terms", key, body)
    for dimension in DIMENSIONS:
        space = _NameSpace(out)
        for index, value in enumerate(doc["dimensions"][dimension]["values"]):
            where = f"dimensions.{dimension}.values[{index}]"
            space.add(normalize(value), where, where)
        for key, body in groups.items():
            if body["dimension"] == dimension:
                space.add_definition("groups", key, body)
    period_space = _NameSpace(out)
    for name in QUARTER_NAMES:
        period_space.add(name, f"분기 {name.upper()}", "")
    for key, body in (doc.get("periods") or {}).items():
        period_space.add_definition("periods", key, body)


def _check_metrics(doc: Mapping[str, Any], bindings: Mapping[str, Any], out: list[Problem]) -> None:
    metrics = doc["metrics"]
    sources = bindings["sources"]
    base_keys = {key for key, body in metrics.items() if body["kind"] == "base"}
    for key, body in metrics.items():
        where = f"metrics.{key}"
        if body["kind"] == "base":
            if body["source"] not in sources:
                out.append(
                    Problem(
                        f"{where}.source",
                        f"'{body['source']}'은(는) bindings.json의 sources에 없다",
                    )
                )
            continue
        try:
            parsed = formula_mod.parse(body["formula"])
        except formula_mod.FormulaError as exc:
            out.append(Problem(f"{where}.formula", f"식의 문법에 맞지 않는다: {exc}"))
        else:
            for name in parsed.names():
                if name in base_keys:
                    continue
                reason = (
                    f"'{name}'은(는) 파생 지표다. 식에는 기초 지표만 쓴다"
                    if name in metrics
                    else f"'{name}'은(는) 정의된 기초 지표가 아니다"
                )
                out.append(Problem(f"{where}.formula", reason))
        if body.get("unit", "krw") == "krw" and body.get("decimals", 0) != 0:
            out.append(Problem(f"{where}.decimals", "단위가 krw면 decimals는 0이다"))


def _check_refs(doc: Mapping[str, Any], out: list[Problem]) -> None:
    metrics = doc["metrics"]
    for section in ("terms", "concepts"):
        for key, body in (doc.get(section) or {}).items():
            where = f"{section}.{key}"
            if "metric" in body and body["metric"] not in metrics:
                out.append(
                    Problem(f"{where}.metric", f"'{body['metric']}'은(는) 지표의 키가 아니다")
                )
            for index, ref in enumerate(body.get("uses", [])):
                kind, _, rest = ref.partition(".")
                at = f"{where}.uses[{index}]"
                if kind == "contract":
                    out.append(Problem(at, f"'{ref}'은(는) 계약의 조항이다. uses로 가리킬 수 없다"))
                elif rest not in (doc.get(_REF_SECTIONS[kind]) or {}):
                    out.append(Problem(at, f"'{ref}'은(는) 없는 정의다"))


def _check_groups(doc: Mapping[str, Any], out: list[Problem]) -> None:
    for key, body in (doc.get("groups") or {}).items():
        dimension = body["dimension"]
        values = doc["dimensions"][dimension]["values"]
        for index, member in enumerate(body["members"]):
            if member not in values:
                out.append(
                    Problem(
                        f"groups.{key}.members[{index}]",
                        f"'{member}'은(는) dimensions.{dimension}의 values에 없다",
                    )
                )


def _check_contracts(doc: Mapping[str, Any], tools: Tools | None, out: list[Problem]) -> None:
    metrics = doc["metrics"]
    seen_tools: dict[str, str] = {}
    for contract_key, contract in (doc.get("contracts") or {}).items():
        where = f"contracts.{contract_key}"
        tool = contract["tool"]
        other = seen_tools.setdefault(tool, contract_key)
        if other != contract_key:
            out.append(
                Problem(f"{where}.tool", f"도구 '{tool}'의 계약이 contracts.{other}에도 있다")
            )
        arguments: frozenset[str] | None = None
        if tools is not None:
            arguments = tools.get(tool)
            if arguments is None:
                out.append(Problem(f"{where}.tool", f"'{tool}'은(는) 도구 파일에 없는 도구다"))

        def need_argument(at: str, name: str, arguments: frozenset[str] | None = arguments) -> None:
            if arguments is not None and name not in arguments:
                out.append(Problem(at, f"'{name}'은(는) 그 도구의 inputSchema에 없는 항목이다"))

        keys: set[str] = set()
        defined: set[tuple[str, str]] = set()  # 앞선 defined 조항이 본 (항목, 축)
        for index, clause in enumerate(contract["clauses"]):
            at = f"{where}.clauses[{index}]"
            if clause["key"] in keys:
                out.append(Problem(f"{at}.key", f"조항의 키 '{clause['key']}'이(가) 겹친다"))
            keys.add(clause["key"])
            check = clause["check"]
            if check == "defined":
                need_argument(f"{at}.argument", clause["argument"])
                defined.add((clause["argument"], clause["dimension"]))
            elif check == "distinct":
                first, second = clause["arguments"]
                need_argument(f"{at}.arguments[0]", first)
                need_argument(f"{at}.arguments[1]", second)
                if not any(
                    (first, dimension) in defined and (second, dimension) in defined
                    for dimension in DIMENSIONS
                ):
                    out.append(
                        Problem(
                            f"{at}.arguments",
                            "두 항목을 같은 축으로 보는 defined 조항이 "
                            "이 조항보다 앞에 항목마다 있어야 한다",
                        )
                    )
            elif check == "metric_at_least":
                metric = clause["metric"]
                if metric not in metrics:
                    out.append(Problem(f"{at}.metric", f"'{metric}'은(는) 지표의 키가 아니다"))
                elif metrics[metric].get("unit", "krw") != "krw":
                    out.append(Problem(f"{at}.metric", f"'{metric}'의 단위가 krw가 아니다"))
                cell = clause["cell"]
                for name in ("department", "expense_item", "quarter"):
                    need_argument(f"{at}.cell.{name}", cell[name])
                need_argument(f"{at}.at_least", clause["at_least"])
                for dimension in DIMENSIONS:
                    if (cell[dimension], dimension) not in defined:
                        out.append(
                            Problem(
                                f"{at}.cell.{dimension}",
                                f"'{cell[dimension]}'을(를) {dimension} 축으로 보는 defined 조항이 "
                                "이 조항보다 앞에 있어야 한다",
                            )
                        )


def _spoken_names(body: Mapping[str, Any]) -> list[str]:
    """메시지에서 찾는 이름: label과 aliases. 맞추는 꼴이다. 키는 넣지 않는다."""
    raw = [body["label"], *body.get("aliases", [])]
    return list(dict.fromkeys(normalize(name) for name in raw))


def _check_relative_years(doc: Mapping[str, Any], out: list[Problem]) -> None:
    """규칙 9. 연도의 말의 이름이 서로 겹치지 않고 다른 것의 이름과도 같지 않다."""
    relative_years = doc.get("relative_years") or {}
    if not relative_years:
        return
    others: dict[str, str] = {}
    for section in ("metrics", "terms", "concepts", "groups", "periods"):
        for key, body in (doc.get(section) or {}).items():
            for name in _spoken_names(body):
                others.setdefault(name, f"{section}.{key}")
    for dimension in DIMENSIONS:
        for index, value in enumerate(doc["dimensions"][dimension]["values"]):
            others.setdefault(normalize(value), f"dimensions.{dimension}.values[{index}]")
    for name in QUARTER_NAMES:
        others.setdefault(name, f"분기 {name.upper()}")
    space = _NameSpace(out)
    for key, body in relative_years.items():
        owner = f"relative_years.{key}"
        for name in _spoken_names(body):
            if name in others:
                out.append(Problem(owner, f"이름 '{name}'이(가) {others[name]}와(과) 겹친다"))
            space.add(name, owner, owner)


def _check_transfer_words(doc: Mapping[str, Any], out: list[Problem]) -> None:
    """규칙 10. 붙는 말(from, to, joins)끼리, 그 밖의 낱말 셋끼리 서로 겹치지 않는다.

    다른 이름 뒤에 붙는 말(objects)과 조회의 말(lookup_ends)은 from, to와 겹치지 않는다.
    금액의 말(number_ends)과 연도, 분기의 말(period_ends)도 서로 겹치지 않는다.

    맞추는 꼴로 같은 말만 겹침이다. 한 말이 다른 말의 앞부분인 것은 겹침이 아니다.
    """
    written = doc.get("transfer_words")
    if not written:
        return
    groups = (
        ("from", "to", "joins"),
        ("other_words", "only_from", "only_to"),
        ("from", "to", "objects"),
        ("from", "to", "lookup_ends"),
        ("number_ends", "period_ends"),
    )
    reported: set[tuple[str, str]] = set()
    for keys in groups:
        seen: dict[str, str] = {}
        for key in keys:
            owner = f"transfer_words.{key}"
            for name in dict.fromkeys(normalize(raw) for raw in written[key]):
                if name in seen and (owner, name) not in reported:
                    reported.add((owner, name))
                    out.append(Problem(owner, f"말 '{name}'이(가) {seen[name]}와(과) 겹친다"))
                seen.setdefault(name, owner)


def transfer_arguments(bindings: Mapping[str, Any] | None = None) -> dict[str, TransferArguments]:
    """bindings.json의 transfer_arguments. 보내는 부서와 받는 부서를 받는 도구와 두 입력의 항목."""
    bindings = default_bindings() if bindings is None else bindings
    return {
        tool: TransferArguments(source=names["from"], target=names["to"])
        for tool, names in bindings["transfer_arguments"].items()
    }


def metric_arguments(bindings: Mapping[str, Any] | None = None) -> dict[str, str]:
    """bindings.json의 metric_arguments. 지표의 이름을 받는 도구와 그 입력의 항목."""
    bindings = default_bindings() if bindings is None else bindings
    return dict(bindings["metric_arguments"])


def tool_outputs(bindings: Mapping[str, Any] | None = None) -> dict[str, frozenset[str]]:
    """bindings.json의 tool_outputs. 도구마다 그 도구가 주는 지표의 id(`metric.<키>`)다.

    물은 지표(asked_metrics)와 같은 꼴이라 그대로 견줄 수 있다.
    """
    bindings = default_bindings() if bindings is None else bindings
    return {
        tool: frozenset(f"metric.{key}" for key in outputs.values())
        for tool, outputs in bindings["tool_outputs"].items()
    }


def tool_output_metrics(bindings: Mapping[str, Any]) -> tuple[str, ...]:
    """bindings.json의 tool_outputs가 가리키는 지표의 키."""
    keys: dict[str, None] = {}
    for outputs in bindings["tool_outputs"].values():
        for metric in outputs.values():
            keys.setdefault(metric)
    return tuple(keys)


def _check_tool_outputs(
    doc: Mapping[str, Any], bindings: Mapping[str, Any], out: list[Problem]
) -> None:
    wanted = tool_output_metrics(bindings)
    metrics = doc["metrics"]
    if any(key in metrics for key in wanted):
        for key in wanted:
            if key not in metrics:
                out.append(
                    Problem(
                        "metrics",
                        f"지표 '{key}'이(가) 없다. bindings.json의 tool_outputs가 가리키는 지표는 "
                        "하나라도 두면 모두 둔다",
                    )
                )


def validate_document(
    doc: Any,
    *,
    directory_name: str | None = None,
    bindings: Mapping[str, Any] | None = None,
    tools: Tools | None = None,
) -> list[Problem]:
    """package.yaml을 읽은 값을 검사해 틀린 곳을 모두 돌려준다. 없으면 빈 목록이다.

    글자(규칙 1)가 틀리면 거기서, 형식(스키마)이 틀리면 거기서 멈춘다.
    나머지 규칙은 형식이 맞는 값에서만 뜻이 있다.
    doc에는 yamlio로 읽은 값을 준다. 겹친 키와 정수의 꼴은 읽을 때만 본다.
    파일을 검사하려면 check_packages나 load_packages를 쓴다.
    """
    bindings = default_bindings() if bindings is None else bindings
    problems: list[Problem] = []
    # 계약의 순서대로 글자, 형식, 나머지 규칙을 보고 앞에서 틀리면 뒤를 보지 않는다.
    # 글자에서 틀린 값의 형식을 보면 형식 오류의 글에 틀린 키와 값이 실린다.
    _text_problems(doc, "", problems)
    if problems:
        return problems
    problems.extend(_schema_problems(doc))
    if problems:
        return problems
    if directory_name is not None and doc["id"] != directory_name:
        problems.append(Problem("id", f"'{doc['id']}'이(가) 디렉터리 이름과 다르다"))
    _check_groups(doc, problems)
    _check_metrics(doc, bindings, problems)
    _check_refs(doc, problems)
    _check_names(doc, problems)
    _check_contracts(doc, tools, problems)
    _check_tool_outputs(doc, bindings, problems)
    _check_relative_years(doc, problems)
    _check_transfer_words(doc, problems)
    return problems
