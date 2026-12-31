"""검사를 통과한 패키지 하나. 이름 풀기와 식 계산이 여기 있다.

Package는 validate.py의 검사를 통과한 값으로만 만든다(loader.py). 그래서 여기의 코드는
가리키는 정의가 있는지, 이름이 겹치는지를 다시 보지 않는다.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

from . import formula as formula_mod
from .canonical import canonical_json, definition_hash, package_version
from .names import QUARTER_NAMES, normalize

# 정의의 종류와 package.yaml의 자리. 이 순서가 모델에게 줄 글의 순서다.
SECTIONS: tuple[tuple[str, str], ...] = (
    ("dimension", "dimensions"),
    ("group", "groups"),
    ("period", "periods"),
    ("metric", "metrics"),
    ("term", "terms"),
    ("concept", "concepts"),
)
DIMENSIONS = ("department", "expense_item")
ALL_QUARTERS = (1, 2, 3, 4)


def iter_definitions(doc: Mapping[str, Any]) -> Iterator[tuple[str, Any]]:
    """패키지의 정의를 (id, 내용)으로 낸다. 계약의 조항까지 든다."""
    for kind, section in SECTIONS:
        for key, body in (doc.get(section) or {}).items():
            yield f"{kind}.{key}", body
    for contract_key, contract in (doc.get("contracts") or {}).items():
        for clause in contract["clauses"]:
            yield f"contract.{contract_key}.{clause['key']}", clause


def names_of(key: str, body: Mapping[str, Any]) -> list[str]:
    """정의의 이름: 키, label, aliases. 맞추는 꼴로 바꾼 것이고 겹치지 않는다."""
    raw = [key, body["label"], *body.get("aliases", [])]
    return list(dict.fromkeys(normalize(name) for name in raw))


@dataclass(frozen=True)
class MetricMatch:
    """풀린 지표. 말로 받았으면 term에 그 말의 키가 있다."""

    metric: str
    term: str | None = None

    @property
    def ref(self) -> str:
        return f"metric.{self.metric}"

    @property
    def via(self) -> str | None:
        return f"term.{self.term}" if self.term is not None else None


@dataclass(frozen=True)
class ScopeMatch:
    """풀린 부서나 비목의 목록. 묶음으로 받았으면 group에 그 묶음의 키가 있다."""

    values: tuple[str, ...]
    group: str | None = None

    @property
    def ref(self) -> str | None:
        return f"group.{self.group}" if self.group is not None else None


@dataclass(frozen=True)
class PeriodMatch:
    """풀린 분기의 목록(1~4). 정의된 기간으로 받았으면 period에 그 키가 있다."""

    quarters: tuple[int, ...]
    period: str | None = None

    @property
    def ref(self) -> str | None:
        return f"period.{self.period}" if self.period is not None else None


@dataclass(frozen=True)
class RelativeYear:
    """앞에 말한 해에서 셈하는 말 하나("작년"). 정의가 아니다. id와 해시가 없다.

    names는 맞추는 꼴의 label과 aliases다. 키는 이름으로 치지 않는다.
    """

    label: str
    names: tuple[str, ...]
    offset: int


@dataclass(frozen=True)
class TransferWords:
    """전용 신청의 문장에서 보내는 부서와 받는 부서를 가리는 말. 정의가 아니다.

    모두 맞추는 꼴이다. request는 그 문장을 알아보는 말, source와 target은 보내는 쪽과 받는
    쪽에 붙는 말(패키지의 from과 to), joins는 뒤의 말로 이어 주는 말, budget은 그 부서의
    예산을 이르는 말, negations는 앞의 말을 물리거나 고치는 말이다. 나머지는 문장에 있어도 되는
    낱말이다. objects는 이름 뒤에 붙어도 되는 말, number_ends는 숫자 뒤에 올 수 있는 말,
    other는 그 밖의 낱말, only_source와 only_target은 한쪽으로 가려졌을 때만 되는 낱말이다.
    period_ends는 연도와 분기의 숫자 뒤에 오는 말, between은 부서와 그 예산을 이르는 말 사이에
    와도 되는 낱말, lookup_ends와 lookup_words는 앞의 메시지가 조회하던 말인지 가리는 말이다.
    """

    request: tuple[str, ...]
    source: tuple[str, ...]
    target: tuple[str, ...]
    joins: tuple[str, ...]
    budget: tuple[str, ...]
    negations: tuple[str, ...]
    objects: tuple[str, ...]
    number_ends: tuple[str, ...]
    other: tuple[str, ...]
    only_source: tuple[str, ...]
    only_target: tuple[str, ...]
    period_ends: tuple[str, ...]
    between: tuple[str, ...]
    lookup_ends: tuple[str, ...]
    lookup_words: tuple[str, ...]


@dataclass(frozen=True)
class TransferArguments:
    """보내는 부서와 받는 부서를 받는 도구의 두 입력 이름. bindings.json의 것이다."""

    source: str
    target: str


@dataclass(frozen=True)
class MetricValue:
    """지표의 값. 소수 decimals 자리까지 반올림한 값에 10^decimals를 곱한 정수로 든다."""

    scaled: int
    decimals: int
    unit: str

    def as_fraction(self) -> Fraction:
        return Fraction(self.scaled, 10**self.decimals)

    def as_number(self) -> int | float:
        """JSON에 넣을 수. 소수 자리가 없으면 정수다."""
        if self.decimals == 0:
            return self.scaled
        return self.scaled / 10**self.decimals

    def __str__(self) -> str:
        if self.decimals == 0:
            return str(self.scaled)
        sign = "-" if self.scaled < 0 else ""
        whole, rest = divmod(abs(self.scaled), 10**self.decimals)
        return f"{sign}{whole}.{rest:0{self.decimals}d}"


@dataclass(frozen=True)
class Package:
    """패키지 하나. doc은 package.yaml을 읽은 값이고 고치지 않는다."""

    id: str
    doc: Mapping[str, Any]
    version: str = field(init=False)
    content: str = field(init=False)
    _definitions: dict[str, Any] = field(init=False, repr=False, compare=False)
    _hashes: dict[str, str] = field(init=False, repr=False, compare=False)
    _formulas: dict[str, formula_mod.Formula] = field(init=False, repr=False, compare=False)
    _metric_names: dict[str, MetricMatch] = field(init=False, repr=False, compare=False)
    _scope_names: dict[str, dict[str, ScopeMatch]] = field(init=False, repr=False, compare=False)
    _period_names: dict[str, PeriodMatch] = field(init=False, repr=False, compare=False)
    _relative_years: tuple[RelativeYear, ...] = field(init=False, repr=False, compare=False)
    _transfer_words: TransferWords | None = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        doc = self.doc
        put = object.__setattr__
        put(self, "content", canonical_json(doc))
        put(self, "version", package_version(doc))
        definitions = dict(iter_definitions(doc))
        put(self, "_definitions", definitions)
        put(self, "_hashes", {ref: definition_hash(ref, body) for ref, body in definitions.items()})
        metrics = doc["metrics"]
        put(
            self,
            "_formulas",
            {
                key: formula_mod.parse(body["formula"])
                for key, body in metrics.items()
                if body["kind"] == "derived"
            },
        )
        metric_names: dict[str, MetricMatch] = {}
        for key, body in metrics.items():
            for name in names_of(key, body):
                metric_names[name] = MetricMatch(metric=key)
        for key, body in (doc.get("terms") or {}).items():
            if "metric" in body:
                for name in names_of(key, body):
                    metric_names[name] = MetricMatch(metric=body["metric"], term=key)
        put(self, "_metric_names", metric_names)
        scope_names: dict[str, dict[str, ScopeMatch]] = {}
        for dimension in DIMENSIONS:
            table: dict[str, ScopeMatch] = {}
            for value in doc["dimensions"][dimension]["values"]:
                table[normalize(value)] = ScopeMatch(values=(value,))
            for key, body in (doc.get("groups") or {}).items():
                if body["dimension"] == dimension:
                    match = ScopeMatch(values=tuple(body["members"]), group=key)
                    for name in names_of(key, body):
                        table[name] = match
            scope_names[dimension] = table
        put(self, "_scope_names", scope_names)
        period_names = {
            name: PeriodMatch(quarters=(index + 1,)) for index, name in enumerate(QUARTER_NAMES)
        }
        for key, body in (doc.get("periods") or {}).items():
            match = PeriodMatch(quarters=tuple(body["quarters"]), period=key)
            for name in names_of(key, body):
                period_names[name] = match
        put(self, "_period_names", period_names)
        relative_years = tuple(
            RelativeYear(
                label=body["label"],
                names=tuple(
                    dict.fromkeys(
                        name
                        for raw in (body["label"], *body.get("aliases", []))
                        if (name := normalize(raw))
                    )
                ),
                offset=int(body["offset"]),
            )
            for body in (doc.get("relative_years") or {}).values()
        )
        put(self, "_relative_years", relative_years)
        written = doc.get("transfer_words")
        transfer_words = None
        if written is not None:

            def words(key: str) -> tuple[str, ...]:
                return tuple(
                    dict.fromkeys(name for raw in written[key] if (name := normalize(raw)))
                )

            transfer_words = TransferWords(
                request=words("request"),
                source=words("from"),
                target=words("to"),
                joins=words("joins"),
                budget=words("budget"),
                negations=words("negations"),
                objects=words("objects"),
                number_ends=words("number_ends"),
                other=words("other_words"),
                only_source=words("only_from"),
                only_target=words("only_to"),
                period_ends=words("period_ends"),
                between=words("between"),
                lookup_ends=words("lookup_ends"),
                lookup_words=words("lookup_words"),
            )
        put(self, "_transfer_words", transfer_words)

    # 정의와 해시

    def refs(self) -> tuple[str, ...]:
        """정의의 id 전부. 조항까지 든다."""
        return tuple(self._definitions)

    def has(self, ref: str) -> bool:
        return ref in self._definitions

    def definition(self, ref: str) -> Any:
        """정의의 내용. 없는 id면 KeyError다."""
        return self._definitions[ref]

    def definition_hash(self, ref: str) -> str:
        """정의의 해시(12자). 없는 id면 KeyError다."""
        return self._hashes[ref]

    def stamp(self, ref: str) -> str:
        """기록에 적는 꼴: <id>@<해시>."""
        return f"{ref}@{self._hashes[ref]}"

    # 축과 지표

    def dimension_values(self, dimension: str) -> tuple[str, ...]:
        """축의 값. 행동 계약의 조항은 입력을 이것과 글자 그대로 견준다."""
        return tuple(self.doc["dimensions"][dimension]["values"])

    def metric_keys(self) -> tuple[str, ...]:
        return tuple(self.doc["metrics"])

    def metric(self, key: str) -> Mapping[str, Any]:
        return self.doc["metrics"][key]

    def is_base(self, key: str) -> bool:
        return self.metric(key)["kind"] == "base"

    def metric_unit(self, key: str) -> str:
        """지표의 단위. 기초 지표는 원(krw)이다."""
        return self.metric(key).get("unit", "krw")

    def base_metrics(self, key: str) -> tuple[str, ...]:
        """이 지표를 계산하는 데 드는 기초 지표의 키. 기초 지표면 자기 하나다."""
        if self.is_base(key):
            return (key,)
        return self._formulas[key].names()

    def formula_text(self, key: str) -> str:
        """파생 지표의 식을 지표의 이름(label)으로 바꿔 쓴 글."""
        labels = {name: self.metric(name)["label"] for name in self._formulas[key].names()}
        return self._formulas[key].render(labels)

    def compute(self, key: str, base: Mapping[str, int]) -> MetricValue | None:
        """범위 안에서 **이미 더한** 기초 값으로 지표의 값을 낸다.

        base는 기초 지표의 키마다 그 범위의 합계(원)다. 줄마다 낸 값을 평균하지 않는다.
        0으로 나누게 되면 None이다. 값이 없다는 뜻이고 0이 아니다.
        순서: 식의 값, percent면 100을 곱함, floor, 반올림(5는 0에서 먼 쪽).
        """
        body = self.metric(key)
        if body["kind"] == "base":
            value = base[key]
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"기초 값이 정수가 아니다: {key}")
            return MetricValue(scaled=value, decimals=0, unit="krw")
        raw = self._formulas[key].evaluate(base)
        if raw is None:
            return None
        unit = body.get("unit", "krw")
        decimals = body.get("decimals", 0)
        if unit == "percent":
            raw *= 100
        floor = body.get("floor")
        if floor is not None and raw < floor:
            raw = Fraction(floor)
        return MetricValue(
            scaled=formula_mod.round_half_away(raw, decimals), decimals=decimals, unit=unit
        )

    # 이름 풀기. 맞는 이름이 없으면 None이다("정의되지 않음"). 비슷한 이름으로 대신 풀지 않는다.

    def resolve_metric(self, name: str) -> MetricMatch | None:
        return self._metric_names.get(normalize(name))

    def resolve_organization(self, name: str) -> ScopeMatch | None:
        return self._scope_names["department"].get(normalize(name))

    def resolve_expense_scope(self, name: str) -> ScopeMatch | None:
        return self._scope_names["expense_item"].get(normalize(name))

    def resolve_period(self, name: str | None) -> PeriodMatch | None:
        """기간을 뺐으면(None) 네 분기 모두다."""
        if name is None:
            return PeriodMatch(quarters=ALL_QUARTERS)
        return self._period_names.get(normalize(name))

    # 앞에 말한 해에서 셈하는 말

    def relative_years(self) -> tuple[RelativeYear, ...]:
        """패키지의 relative_years. 없으면 비어 있다. 쓰는 곳은 대화의 조회 조건 하나다.

        정의가 아니라서 refs(), definition(), 이름 풀기, 고르기에 들지 않는다.
        """
        return self._relative_years

    # 전용 신청의 부서를 가리는 말

    def transfer_words(self) -> TransferWords | None:
        """패키지의 transfer_words. 없으면 None이다. 쓰는 곳은 대화의 조회 조건 하나다.

        정의가 아니라서 refs(), definition(), 이름 풀기, 고르기에 들지 않는다.
        """
        return self._transfer_words

    # 계약

    def contract_for_tool(self, tool: str) -> tuple[str, Mapping[str, Any]] | None:
        """그 도구의 계약 (계약의 키, 내용). 없으면 None이다. 도구 하나에 계약은 하나다."""
        for key, contract in (self.doc.get("contracts") or {}).items():
            if contract["tool"] == tool:
                return key, contract
        return None
