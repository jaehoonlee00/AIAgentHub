"""검사 규칙. 번호는 contracts/context/README.md의 "검사"를 따른다.

규칙마다 그것을 어긴 패키지가 실패하고, 어느 자리가 왜 틀렸는지 나오는지 본다.
"""

import copy
from collections.abc import Callable
from typing import Any

import pytest
from aiagenthub_context import check_packages, default_bindings, validate_document

from .conftest import PACKAGES_DIR, TOOLS_DIR

type Doc = dict[str, Any]


def problems(doc: Doc, **kwargs: Any) -> list[tuple[str, str]]:
    found = validate_document(doc, directory_name="finance-budget", **kwargs)
    return [(p.where, p.reason) for p in found]


def one(doc: Doc, where: str, word: str, **kwargs: Any) -> None:
    """틀린 곳이 정확히 하나이고, 자리가 where이며 이유에 word가 있다."""
    found = problems(doc, **kwargs)
    assert len(found) == 1, found
    assert found[0][0] == where, found
    assert word in found[0][1], found


def clauses(doc: Doc) -> list[Doc]:
    return doc["contracts"]["budget_transfer"]["clauses"]


def test_repository_package_passes(doc: Doc) -> None:
    assert problems(doc) == []
    report = check_packages(PACKAGES_DIR, tools_dir=TOOLS_DIR)
    assert report.ok
    assert list(report.packages) == ["finance-budget"]


# AC-M2-01의 틀린 패키지 셋


def test_ac_m2_01_group_points_at_missing_expense_item(doc: Doc) -> None:
    doc["groups"]["travel"]["members"] = ["국내출장비", "항공출장비"]
    one(
        doc,
        "groups.travel.members[1]",
        "'항공출장비'은(는) dimensions.expense_item의 values에 없다",
    )


def test_ac_m2_01_alias_on_two_metrics(doc: Doc) -> None:
    doc["metrics"]["execution_balance"]["aliases"] = ["잔액"]
    one(doc, "terms.balance", "이름 '잔액'이(가) metrics.execution_balance와(과) 겹친다")


def test_ac_m2_01_formula_uses_undefined_value(doc: Doc) -> None:
    doc["metrics"]["execution_rate"]["formula"] = "spent / budget_total"
    one(doc, "metrics.execution_rate.formula", "'budget_total'은(는) 정의된 기초 지표가 아니다")


# 형식과 규칙 1


def test_schema_violation_is_reported_with_its_place(doc: Doc) -> None:
    doc["metrics"]["allocated"]["sql"] = "select 1"
    found = problems(doc)
    assert len(found) == 1
    assert found[0][0] == "metrics.allocated"
    assert "형식에 맞지 않는다" in found[0][1]


@pytest.mark.parametrize(
    "source",
    ["ledger.budgets.allocated", "select allocated from budgets", "budgets;drop", "Budget"],
)
def test_source_that_looks_like_sql_or_a_table_is_rejected(doc: Doc, source: str) -> None:
    doc["metrics"]["allocated"]["source"] = source
    found = problems(doc)
    assert found and found[0][0].startswith("metrics.allocated")


def test_id_must_equal_directory_name(doc: Doc) -> None:
    doc["id"] = "other"
    one(doc, "id", "디렉터리 이름과 다르다")


@pytest.mark.parametrize(
    "char", ["\n", "\u2028", "\u2029", "\u202e", "\u200b", "\u0000", "\u001b", "\ufeff", "\u00ad"]
)
def test_invisible_characters_are_rejected_anywhere(doc: Doc, char: str) -> None:
    doc["metrics"]["spent"]["description"] = "이미 쓴 금액." + char
    found = problems(doc)
    assert "metrics.spent.description" in [w for w, _ in found], found
    assert f"U+{ord(char):04X}" in found[0][1]
    doc["metrics"]["spent"]["description"] = "이미 쓴 금액."
    doc["groups"]["travel"]["aliases"] = ["출장" + char + "비"]
    assert problems(doc)[0][0] == "groups.travel.aliases[0]"


def test_department_value_with_a_hangul_filler_is_rejected(doc: Doc) -> None:
    """`영업1팀`과 `영업1팀ㅤ`(U+3164)은 눈으로 가릴 수 없다. 두 값이 다른 부서로 통과하지 않는다."""
    doc["dimensions"]["department"]["values"].append("영업1팀\u3164")
    one(doc, "dimensions.department.values[5]", "보이지 않는 글자가 있다")
    assert problems(doc)[0][1].endswith(": U+3164")


def test_values_given_directly_are_checked_like_a_file(doc: Doc) -> None:
    """읽은 값을 직접 받아도 키의 글자와 NFC를 본다."""
    import unicodedata

    doc["groups"]["travel\u3164"] = doc["groups"]["travel"]
    one(doc, "groups의 키", "U+3164")  # 형식의 글에 틀린 키가 실리지 않게 글자에서 멈춘다
    del doc["groups"]["travel\u3164"]
    doc["title"] = unicodedata.normalize("NFD", "예산")
    one(doc, "title", "NFC가 아니다")


@pytest.mark.parametrize("value", ["SECRET_KEY=abc123 TOKEN=xyz", 3, ["SECRET_KEY=abc123"], None])
def test_top_level_value_that_is_not_an_object_is_not_echoed(value: object) -> None:
    """심볼릭 링크로 다른 파일을 읽게 해도 그 파일의 글이 오류의 글에 실리지 않는다."""
    found = validate_document(value)
    assert [(p.where, p.reason) for p in found] == [
        ("맨 위", "형식에 맞지 않는다: 맨 위의 값이 객체가 아니다")
    ]


# 규칙 2, 3


def test_rule_2_group_member_must_be_a_value_of_its_dimension(doc: Doc) -> None:
    doc["groups"]["sales_division"]["members"] = ["영업1팀", "국내출장비"]  # 다른 축의 값
    one(doc, "groups.sales_division.members[1]", "dimensions.department")


def test_rule_3_source_must_be_in_bindings(doc: Doc) -> None:
    doc["metrics"]["allocated"]["source"] = "budget_planned"
    one(doc, "metrics.allocated.source", "bindings.json의 sources에 없다")
    bindings = dict(default_bindings())
    bindings["sources"] = {**bindings["sources"], "budget_planned": {}}
    assert problems(doc, bindings=bindings) == []


# 규칙 4


def test_rule_4_formula_outside_the_grammar(doc: Doc) -> None:
    doc["metrics"]["execution_rate"]["formula"] = "spent / (allocated"
    one(doc, "metrics.execution_rate.formula", "식의 문법에 맞지 않는다")


def test_rule_4_formula_cannot_use_a_derived_metric(doc: Doc) -> None:
    doc["metrics"]["execution_rate"]["formula"] = "spent / available_balance"
    one(doc, "metrics.execution_rate.formula", "'available_balance'은(는) 파생 지표다")


def test_rule_4_krw_has_no_decimals(doc: Doc) -> None:
    doc["metrics"]["available_balance"]["decimals"] = 1
    one(doc, "metrics.available_balance.decimals", "krw면 decimals는 0")


# 규칙 5


def test_rule_5_term_metric_must_be_a_metric(doc: Doc) -> None:
    doc["terms"]["balance"]["metric"] = "unspent"
    one(doc, "terms.balance.metric", "지표의 키가 아니다")


@pytest.mark.parametrize(
    "ref", ["term.surplus", "metric.unspent", "group.none", "period.none", "concept.none"]
)
def test_rule_5_uses_must_exist(doc: Doc, ref: str) -> None:
    doc["terms"]["shortage"]["uses"] = [ref]
    one(doc, "terms.shortage.uses[0]", "없는 정의다")
    doc["terms"]["shortage"]["uses"] = ["term.balance"]
    doc["concepts"]["policy_excess"]["uses"] = [ref]
    one(doc, "concepts.policy_excess.uses[0]", "없는 정의다")


def test_rule_5_uses_cannot_point_at_a_clause(doc: Doc) -> None:
    doc["terms"]["shortage"]["uses"] = ["contract.budget_transfer.sufficient_balance"]
    one(doc, "terms.shortage.uses[0]", "계약의 조항이다")


def test_rule_5_uses_may_point_at_a_dimension(doc: Doc) -> None:
    doc["concepts"]["policy_excess"]["uses"] = ["dimension.department"]
    assert problems(doc) == []


# 규칙 6


def test_rule_6_metric_names_compare_after_normalizing(doc: Doc) -> None:
    doc["metrics"]["execution_balance"]["aliases"] = [" 가용   잔액"]  # 형식(word)이 먼저 막는다
    assert problems(doc)[0][0] == "metrics.execution_balance.aliases[0]"
    doc["metrics"]["execution_balance"]["aliases"] = ["가용  잔액"]  # 이어진 공백
    one(doc, "metrics.execution_balance", "'가용 잔액'이(가) metrics.available_balance")
    doc["metrics"]["execution_balance"]["aliases"] = ["SPENT"]  # 키와도, 대소문자를 맞춰서
    one(doc, "metrics.execution_balance", "'spent'이(가) metrics.spent")


def test_rule_6_term_without_metric_is_not_a_metric_name(doc: Doc) -> None:
    doc["terms"]["shortage"]["aliases"] = ["모자라", "초과"]  # metrics.overspent의 별칭과 같다
    assert problems(doc) == []


def test_rule_6_department_value_and_group_name(doc: Doc) -> None:
    doc["groups"]["tech_division"]["aliases"] = ["영업1팀"]
    one(doc, "groups.tech_division", "'영업1팀'이(가) dimensions.department.values[0]")


def test_rule_6_expense_groups_and_values(doc: Doc) -> None:
    doc["groups"]["trip"] = {
        "label": "출장비",
        "dimension": "expense_item",
        "members": ["국내출장비"],
    }
    one(doc, "groups.trip", "'출장비'이(가) groups.travel")
    del doc["groups"]["trip"]
    doc["groups"]["travel"]["label"] = "교육훈련비"
    one(doc, "groups.travel", "dimensions.expense_item.values[2]")


def test_rule_6_names_of_different_dimensions_may_repeat(doc: Doc) -> None:
    doc["groups"]["tech_division"]["aliases"] = ["출장비"]  # 부서 묶음과 비목 묶음
    assert problems(doc) == []


def test_rule_6_values_that_normalize_to_the_same_name(doc: Doc) -> None:
    doc["dimensions"]["department"]["values"] += ["Dev팀", "dev팀"]
    one(doc, "dimensions.department.values[6]", "겹친다")


@pytest.mark.parametrize("alias", ["Q3", "q3", "상반기", "first_half"])
def test_rule_6_period_names(doc: Doc, alias: str) -> None:
    doc["periods"]["second_half"]["aliases"] = [alias]
    one(doc, "periods.second_half", "겹친다")


# 규칙 7


def tools() -> dict[str, frozenset[str]]:
    from aiagenthub_context import load_tools

    return load_tools(TOOLS_DIR)


def test_rule_7a_tool_must_exist_in_tool_files(doc: Doc) -> None:
    doc["contracts"]["budget_transfer"]["tool"] = "transfer_budget"
    found = problems(doc, tools=tools())
    assert (
        "contracts.budget_transfer.tool",
        "'transfer_budget'은(는) 도구 파일에 없는 도구다",
    ) in found
    assert problems(doc) == []  # 서비스는 도구 파일을 보지 않는다


def _rename(path: str) -> Callable[[Doc], None]:
    def change(doc: Doc) -> None:
        clause_index, *rest = path.split(".")
        target: Any = clauses(doc)[int(clause_index)]
        for part in rest[:-1]:
            target = target[part]
        last = rest[-1]
        if last.isdigit():
            target[int(last)] = "no_such_argument"
        else:
            target[last] = "no_such_argument"

    return change


@pytest.mark.parametrize(
    ("path", "where"),
    [
        ("0.argument", "clauses[0].argument"),
        ("3.arguments.1", "clauses[3].arguments[1]"),
        ("4.cell.department", "clauses[4].cell.department"),
        ("4.cell.expense_item", "clauses[4].cell.expense_item"),
        ("4.cell.quarter", "clauses[4].cell.quarter"),
        ("4.at_least", "clauses[4].at_least"),
    ],
)
def test_rule_7a_arguments_must_be_in_the_input_schema(doc: Doc, path: str, where: str) -> None:
    _rename(path)(doc)
    found = problems(doc, tools=tools())
    expected = (
        f"contracts.budget_transfer.{where}",
        "'no_such_argument'은(는) 그 도구의 inputSchema에 없는 항목이다",
    )
    assert expected in found


def test_rule_7b_one_contract_per_tool_in_a_package(doc: Doc) -> None:
    doc["contracts"]["second"] = doc["contracts"]["budget_transfer"]
    one(doc, "contracts.second.tool", "계약이 contracts.budget_transfer에도 있다")


def test_rule_7b_one_contract_per_tool_across_packages(doc: Doc, write) -> None:
    write(doc)
    other = dict(doc, id="other-budget")
    root = write(other)
    report = check_packages(root)
    assert [p.line() for p in report.problems] == [
        "other-budget/package.yaml: contracts.budget_transfer.tool: "
        "도구 'request_budget_transfer'의 계약이 패키지 finance-budget에도 있다"
    ]
    assert list(report.packages) == ["finance-budget"]


def test_rule_7b_wrong_package_still_holds_its_other_tools(doc: Doc, write) -> None:
    """겹쳐서 틀린 패키지의 다른 도구와 겹치는 것도 한 번에 드러난다."""
    write(doc)
    middle, last = copy.deepcopy(doc), copy.deepcopy(doc)
    middle["id"], last["id"] = "other-a", "other-b"
    middle["contracts"]["second"] = copy.deepcopy(middle["contracts"]["budget_transfer"])
    middle["contracts"]["second"]["tool"] = "other_tool"
    last["contracts"] = {"second": copy.deepcopy(middle["contracts"]["second"])}
    write(middle)
    root = write(last)
    report = check_packages(root)
    assert [p.line() for p in report.problems] == [
        "other-a/package.yaml: contracts.budget_transfer.tool: "
        "도구 'request_budget_transfer'의 계약이 패키지 finance-budget에도 있다",
        "other-b/package.yaml: contracts.second.tool: "
        "도구 'other_tool'의 계약이 패키지 other-a에도 있다",
    ]
    assert list(report.packages) == ["finance-budget"]


def test_rule_7b_clause_keys_are_unique(doc: Doc) -> None:
    clauses(doc)[3]["key"] = "sender_defined"
    one(doc, "contracts.budget_transfer.clauses[3].key", "겹친다")


def test_rule_7b_metric_at_least_needs_a_krw_metric(doc: Doc) -> None:
    clauses(doc)[4]["metric"] = "execution_rate"
    one(doc, "contracts.budget_transfer.clauses[4].metric", "단위가 krw가 아니다")
    clauses(doc)[4]["metric"] = "balance"  # 말은 쓰지 않는다
    one(doc, "contracts.budget_transfer.clauses[4].metric", "지표의 키가 아니다")
    clauses(doc)[4]["metric"] = "spent"  # 기초 지표는 원이다
    assert problems(doc) == []


def test_rule_7c_cell_needs_an_earlier_defined_clause(doc: Doc) -> None:
    moved = clauses(doc).pop(2)  # item_defined를 맨 뒤로. 있기는 하지만 앞이 아니다
    clauses(doc).append(moved)
    one(doc, "contracts.budget_transfer.clauses[3].cell.expense_item", "앞에 있어야 한다")


def test_rule_7c_defined_must_look_at_the_same_dimension(doc: Doc) -> None:
    clauses(doc)[0]["dimension"] = "expense_item"  # 보내는 부서를 비목 축으로 본다
    found = [w for w, _ in problems(doc)]
    assert "contracts.budget_transfer.clauses[4].cell.department" in found
    assert "contracts.budget_transfer.clauses[3].arguments" in found


def test_rule_7c_cell_must_be_the_defined_argument(doc: Doc) -> None:
    clauses(doc)[4]["cell"]["department"] = "to_department"
    assert problems(doc) == []  # 받는 부서도 앞에서 보았다
    del clauses(doc)[1]  # receiver_defined를 뺀다
    found = [w for w, _ in problems(doc)]
    assert found == [
        "contracts.budget_transfer.clauses[2].arguments",
        "contracts.budget_transfer.clauses[3].cell.department",
    ]


def test_rule_7d_distinct_needs_both_arguments_defined_before_it(doc: Doc) -> None:
    moved = clauses(doc).pop(3)  # different_departments를 맨 앞으로
    clauses(doc).insert(0, moved)
    one(doc, "contracts.budget_transfer.clauses[0].arguments", "같은 축")


def test_rule_7d_distinct_needs_one_shared_dimension(doc: Doc) -> None:
    clauses(doc)[3]["arguments"] = ["from_department", "expense_item"]  # 축이 다르다
    one(doc, "contracts.budget_transfer.clauses[3].arguments", "같은 축")
    # 한 항목을 보는 defined가 여럿이어도 함께 걸리는 축이 하나 있으면 된다
    extra = {
        "key": "sender_also_item",
        "description": "시험용.",
        "check": "defined",
        "argument": "from_department",
        "dimension": "expense_item",
    }
    clauses(doc).insert(3, extra)
    assert problems(doc) == []


# 규칙 8


def test_rule_8_tool_output_metrics_all_or_none(doc: Doc) -> None:
    del doc["metrics"]["overspent"]
    one(doc, "metrics", "지표 'overspent'이(가) 없다")


def test_rule_8_package_without_any_tool_output_metric_passes(doc: Doc) -> None:
    minimal = {
        "schema_version": 1,
        "id": "finance-budget",
        "title": "작은 패키지",
        "dimensions": doc["dimensions"],
        "metrics": {
            "planned": {
                "label": "계획",
                "description": "계획한 금액.",
                "kind": "base",
                "source": "budget_allocated",
            }
        },
    }
    assert problems(minimal) == []


# 앞에 말한 해에서 셈하는 말과 규칙 9


def test_package_without_relative_years_passes(doc: Doc) -> None:
    del doc["relative_years"]
    assert problems(doc) == []


@pytest.mark.parametrize(
    ("body", "where"),
    [
        ({"label": "전년"}, "relative_years.previous"),  # offset이 없다
        ({"label": "전년", "offset": -10}, "relative_years.previous.offset"),
        ({"label": "전년", "offset": 10}, "relative_years.previous.offset"),
        ({"label": "전년", "offset": "-1"}, "relative_years.previous.offset"),
        ({"label": "전년", "offset": True}, "relative_years.previous.offset"),
        ({"offset": -1}, "relative_years.previous"),  # label이 없다
        ({"label": "전년", "offset": -1, "description": "지난 해"}, "relative_years.previous"),
        ({"label": "전년", "offset": -1, "uses": ["term.balance"]}, "relative_years.previous"),
    ],
)
def test_relative_year_must_follow_the_schema(doc: Doc, body: Doc, where: str) -> None:
    doc["relative_years"]["previous"] = body
    one(doc, where, "형식에 맞지 않는다")


def test_relative_year_key_has_the_form_of_other_keys(doc: Doc) -> None:
    doc["relative_years"]["작년"] = {"label": "전년", "offset": -1}
    one(doc, "relative_years", "형식에 맞지 않는다")


@pytest.mark.parametrize("offset", [-9, 0, 9])
def test_relative_year_offsets_at_the_edges_pass(doc: Doc, offset: int) -> None:
    doc["relative_years"]["previous"] = {"label": "전년", "aliases": ["전년도"], "offset": offset}
    assert problems(doc) == []


@pytest.mark.parametrize(
    ("name", "other"),
    [
        ("가용 잔액", "metrics.available_balance"),
        ("초과", "metrics.overspent"),  # 별칭
        ("부족", "terms.shortage"),  # 지표가 없는 말도 견준다
        ("남은  예산", "terms.balance"),  # 맞추는 꼴로 맞춘 뒤 견준다
        ("규정", "concepts.policy_excess"),
        ("영업본부", "groups.sales_division"),
        ("하반기", "periods.second_half"),
        ("영업1팀", "dimensions.department.values[0]"),
        ("해외출장비", "dimensions.expense_item.values[1]"),
        ("Q4", "분기 Q4"),
    ],
)
def test_rule_9_name_equal_to_a_name_of_something_else(doc: Doc, name: str, other: str) -> None:
    for place in ("label", "aliases"):
        changed = copy.deepcopy(doc)
        body = changed["relative_years"]["last_year"]
        body[place] = name if place == "label" else [name]
        found = problems(changed)
        assert len(found) == 1 and found[0][0] == "relative_years.last_year", found
        assert f"{other}와(과) 겹친다" in found[0][1], found


def test_rule_9_names_of_two_year_words_overlap(doc: Doc) -> None:
    doc["relative_years"]["next_year"]["aliases"] = ["지난해"]
    one(doc, "relative_years.next_year", "relative_years.last_year와(과) 겹친다")
    doc["relative_years"]["next_year"]["aliases"] = ["올 해"]
    assert problems(doc) == []  # 일부만 맞는 것은 겹침이 아니다


def test_rule_9_does_not_compare_keys_or_names_within_one_word(doc: Doc) -> None:
    # 키로는 메시지에서 찾지 않는다. 다른 정의의 키와 같은 label도, 키가 같은 것도 된다.
    doc["relative_years"]["balance"] = {"label": "shortage", "aliases": ["Shortage"], "offset": 2}
    assert problems(doc) == []


# 전용 신청의 부서를 가리는 말과 규칙 10


def test_package_without_transfer_words_passes(doc: Doc) -> None:
    del doc["transfer_words"]
    assert problems(doc) == []


@pytest.mark.parametrize(
    ("change", "where"),
    [
        ({"request": []}, "transfer_words.request"),
        ({"from": []}, "transfer_words.from"),
        ({"to": []}, "transfer_words.to"),
        ({"to": ["으로", "으로"]}, "transfer_words.to"),
        ({"to": [" 으로"]}, "transfer_words.to[0]"),
        ({"budget": "예산"}, "transfer_words.budget"),
        ({"description": "가리는 말"}, "transfer_words"),
    ],
)
def test_transfer_words_must_follow_the_schema(doc: Doc, change: Doc, where: str) -> None:
    doc["transfer_words"] |= change
    one(doc, where, "형식에 맞지 않는다")


@pytest.mark.parametrize(
    "missing",
    [
        "request",
        "from",
        "to",
        "joins",
        "budget",
        "negations",
        "objects",
        "number_ends",
        "other_words",
        "only_from",
        "only_to",
        "period_ends",
        "between",
        "lookup_ends",
        "lookup_words",
    ],
)
def test_transfer_words_need_every_list(doc: Doc, missing: str) -> None:
    del doc["transfer_words"][missing]
    one(doc, "transfer_words", "형식에 맞지 않는다")


def test_transfer_words_may_leave_joins_and_budget_empty(doc: Doc) -> None:
    doc["transfer_words"] |= {
        "joins": [],
        "budget": [],
        "negations": [],
        "objects": [],
        "number_ends": [],
        "other_words": [],
        "only_from": [],
        "only_to": [],
        "period_ends": [],
        "between": [],
        "lookup_ends": [],
        "lookup_words": [],
    }
    assert problems(doc) == []


@pytest.mark.parametrize(
    ("change", "where", "other"),
    [
        ({"to": ["으로", "에서"]}, "transfer_words.to", "transfer_words.from"),
        ({"joins": ["의", "로"]}, "transfer_words.joins", "transfer_words.to"),
        ({"joins": ["한테서"]}, "transfer_words.joins", "transfer_words.from"),
        ({"only_from": ["신청해"]}, "transfer_words.only_from", "transfer_words.other_words"),
        ({"only_to": ["끌어오게"]}, "transfer_words.only_to", "transfer_words.only_from"),
        ({"objects": ["로"]}, "transfer_words.objects", "transfer_words.to"),
        ({"lookup_ends": ["에서"]}, "transfer_words.lookup_ends", "transfer_words.from"),
        ({"period_ends": ["원"]}, "transfer_words.period_ends", "transfer_words.number_ends"),
    ],
)
def test_attached_words_of_transfer_do_not_overlap(
    doc: Doc, change: Doc, where: str, other: str
) -> None:
    doc["transfer_words"] |= change
    one(doc, where, f"{other}와(과) 겹친다")
