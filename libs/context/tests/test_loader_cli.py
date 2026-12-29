"""디렉터리를 읽는 일과 검사 명령. 끝나는 꼴은 contracts/context/README.md의 "검사"와 "읽는 때"."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from aiagenthub_context import (
    ContextDirectoryError,
    InvalidPackagesError,
    check_packages,
    load_packages,
)
from aiagenthub_context.__main__ import main

from .conftest import PACKAGES_DIR, ROOT, TOOLS_DIR


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(["check", *args])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_command_passes_on_the_repository_package(capsys) -> None:
    code, out, err = run(capsys, str(PACKAGES_DIR), "--tools-dir", str(TOOLS_DIR))
    version = load_packages(PACKAGES_DIR)["finance-budget"].version
    assert (code, out, err) == (0, f"finance-budget@{version}\n", "")


def test_command_defaults_and_module_entry_point() -> None:
    """디렉터리를 빼면 packages/context와 contracts/tools다. python -m으로 돈다."""
    result = subprocess.run(
        [sys.executable, "-m", "aiagenthub_context", "check"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("finance-budget@")


def test_make_check_runs_the_command() -> None:
    script = (ROOT / "scripts/code-checks.sh").read_text(encoding="utf-8")
    assert "run python -m aiagenthub_context check\n" in script


def test_command_prints_one_line_per_problem_and_exits_1(doc, write, capsys) -> None:
    """AC-M2-01: 틀린 셋이 각각 실패하고 어느 항목이 왜 틀렸는지 나온다."""
    doc["groups"]["travel"]["members"] = ["국내출장비", "항공출장비"]
    doc["metrics"]["execution_balance"]["aliases"] = ["잔액"]
    doc["metrics"]["execution_rate"]["formula"] = "spent / budget_total"
    code, out, err = run(capsys, str(write(doc)), "--tools-dir", str(TOOLS_DIR))
    assert code == 1 and err == ""
    assert out.splitlines() == [
        "finance-budget/package.yaml: groups.travel.members[1]: "
        "'항공출장비'은(는) dimensions.expense_item의 values에 없다",
        "finance-budget/package.yaml: metrics.execution_rate.formula: "
        "'budget_total'은(는) 정의된 기초 지표가 아니다",
        "finance-budget/package.yaml: terms.balance: "
        "이름 '잔액'이(가) metrics.execution_balance와(과) 겹친다",
    ]


def test_each_ac_m2_01_change_fails_alone(doc, write, capsys) -> None:
    import copy

    changes = {
        "groups.travel.members[1]": lambda d: d["groups"]["travel"].update(
            members=["국내출장비", "항공출장비"]
        ),
        "terms.balance": lambda d: d["metrics"]["execution_balance"].update(aliases=["잔액"]),
        "metrics.execution_rate.formula": lambda d: d["metrics"]["execution_rate"].update(
            formula="spent / budget_total"
        ),
    }
    for where, change in changes.items():
        changed = copy.deepcopy(doc)
        change(changed)
        code, out, _ = run(capsys, str(write(changed)), "--tools-dir", str(TOOLS_DIR))
        assert code == 1
        assert out.count("\n") == 1 and f"package.yaml: {where}: " in out


def test_missing_or_unreadable_directory_exits_2(tmp_path: Path, capsys) -> None:
    code, out, err = run(capsys, str(tmp_path / "none"))
    assert (code, out) == (2, "") and "패키지의 디렉터리가 없다" in err
    a_file = tmp_path / "file"
    a_file.write_text("x")
    code, out, err = run(capsys, str(a_file))
    assert (code, out) == (2, "") and "읽을 수 없다" in err
    with pytest.raises(ContextDirectoryError):
        load_packages(tmp_path / "none")


@pytest.mark.skipif(os.geteuid() == 0, reason="root는 권한 없는 디렉터리도 읽는다")
def test_directory_without_permission_exits_2(tmp_path: Path, capsys) -> None:
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        code, _, err = run(capsys, str(locked))
    finally:
        locked.chmod(0o700)
    assert code == 2 and "읽을 수 없다" in err


def test_directory_without_any_package_exits_2(tmp_path: Path, capsys) -> None:
    """패키지가 하나도 없는 것을 통과로 두지 않는다. 서비스에서는 config.invalid다."""
    (tmp_path / "README.md").write_text("파일은 보지 않는다")
    (tmp_path / ".git").mkdir()
    code, out, err = run(capsys, str(tmp_path), "--tools-dir", str(TOOLS_DIR))
    assert (code, out) == (2, "") and "패키지가 하나도 없다" in err
    with pytest.raises(ContextDirectoryError, match="하나도 없다"):
        load_packages(tmp_path)


def test_missing_tools_directory_exits_2(tmp_path: Path, capsys) -> None:
    code, out, err = run(capsys, str(PACKAGES_DIR), "--tools-dir", str(tmp_path / "none"))
    assert (code, out) == (2, "") and "도구 파일의 디렉터리가 없다" in err
    (tmp_path / "broken.json").write_text("{")
    code, _, err = run(capsys, str(PACKAGES_DIR), "--tools-dir", str(tmp_path))
    assert code == 2 and "도구 파일을 읽을 수 없다" in err


def test_directory_without_package_yaml_is_a_wrong_package(doc, write, capsys) -> None:
    """이름을 잘못 적었거나 한 단계 깊이 넣은 패키지가 조용히 빠지지 않는다."""
    root = write(doc)
    (root / "empty").mkdir()
    nested = root / "deep" / "finance-budget"
    nested.mkdir(parents=True)
    (nested / "package.yaml").write_text((root / "finance-budget/package.yaml").read_text())
    (root / ".hidden").mkdir()
    code, out, _ = run(capsys, str(root), "--tools-dir", str(TOOLS_DIR))
    assert code == 1
    assert out.splitlines() == ["deep/package.yaml: 파일이 없다", "empty/package.yaml: 파일이 없다"]
    with pytest.raises(InvalidPackagesError) as caught:
        load_packages(root)
    assert caught.value.report.problem_counts() == {"deep": 1, "empty": 1}
    assert "파일이 없다" not in str(caught.value)  # 틀린 곳의 내용은 예외의 글에 넣지 않는다


def test_wrong_directory_name_and_unreadable_yaml(doc, write, capsys) -> None:
    write(doc, name="budget")
    root = write(doc, name="broken", text="id: [")
    code, out, _ = run(capsys, str(root), "--tools-dir", str(TOOLS_DIR))
    assert code == 1
    lines = out.splitlines()
    assert lines[0].startswith("broken/package.yaml: 맨 위: YAML로 읽을 수 없다")
    assert lines[1] == "budget/package.yaml: id: 'finance-budget'이(가) 디렉터리 이름과 다르다"


def test_output_cannot_carry_terminal_control_characters(doc, write, capsys) -> None:
    doc["title"] = "제목\u001b[2J"
    code, out, _ = run(capsys, str(write(doc)), "--tools-dir", str(TOOLS_DIR))
    assert code == 1
    assert "\u001b" not in out and "U+001B" in out


def test_service_load_matches_the_command_except_tool_files(doc, write) -> None:
    """서비스는 도구 파일을 읽지 않는다. 규칙 7의 (가)는 검사 명령만 본다."""
    doc["contracts"]["budget_transfer"]["tool"] = "transfer_budget"
    root = write(doc)
    assert not check_packages(root, tools_dir=TOOLS_DIR).ok
    assert list(load_packages(root)) == ["finance-budget"]


@pytest.mark.parametrize(
    "text",
    [
        "schema_version: !!bool maybe",
        'schema_version: !!int ""',
        "schema_version: 1\nfloor: 0x" + "f" * 6000,
        'schema_version: 1\ndescription: "x\\ud800y"',
    ],
)
def test_no_input_escapes_as_another_exception(doc, write, capsys, text: str) -> None:
    """파일의 글이 무엇이든 틀린 곳 한 줄로 끝나고, 다른 틀린 패키지도 함께 보고된다."""
    write(doc, name="broken", text="id: [")
    root = write(doc, name="odd", text=text)
    code, out, err = run(capsys, str(root), "--tools-dir", str(TOOLS_DIR))
    assert code == 1 and err == ""
    lines = out.splitlines()
    assert lines[0].startswith("broken/package.yaml: ") and lines[1].startswith(
        "odd/package.yaml: "
    )
    with pytest.raises(InvalidPackagesError) as caught:
        load_packages(root)
    assert caught.value.report.problem_counts().keys() == {"broken", "odd"}
    assert str(caught.value) == "틀린 패키지 2개"  # 파일에서 온 글은 예외의 글에 없다


def test_unexpected_error_becomes_a_problem_without_its_message(doc, write, monkeypatch) -> None:
    """마지막 막. 예상 밖의 예외는 그 패키지의 틀린 곳이 되고, 예외의 글은 싣지 않는다."""
    from aiagenthub_context import loader

    def explode(*args: object, **kwargs: object) -> None:
        raise KeyError("파일에서 온 글 SECRET-MARKER")

    write(doc, name="other", text="id: [")
    root = write(doc)
    monkeypatch.setattr(loader, "validate_document", explode)
    report = check_packages(root)
    lines = [p.line() for p in report.problems]
    assert lines[0] == "finance-budget/package.yaml: 읽는 중에 오류가 났다 (KeyError)"
    assert lines[1].startswith("other/package.yaml: ") and len(lines) == 2
    assert not report.packages
    # 예외의 종류는 틀린 곳의 글과 따로 나온다. 형식만 틀린 패키지(other)에는 없다.
    assert report.error_types == {"finance-budget": "KeyError"}
    assert report.invalid_fields() == [
        {"package": "finance-budget", "problems": 1, "error_type": "KeyError"},
        {"package": "other", "problems": 1},
    ]
    with pytest.raises(InvalidPackagesError) as caught:
        load_packages(root)
    assert caught.value.report.invalid_fields() == report.invalid_fields()
    assert "SECRET-MARKER" not in repr(caught.value.report) + str(caught.value)


def test_error_type_is_a_bare_class_name(doc, write, monkeypatch) -> None:
    """error_type은 클래스 이름 하나다. 예외의 글, repr, 모듈의 경로가 섞이지 않는다."""
    from aiagenthub_context import loader

    class OddError(Exception):
        def __str__(self) -> str:
            return "글 SECRET-MARKER /etc/passwd"

        __repr__ = __str__

    def explode(*args: object, **kwargs: object) -> None:
        raise OddError("SECRET-MARKER") from ValueError("SECRET-MARKER")

    root = write(doc)
    monkeypatch.setattr(loader, "validate_document", explode)
    report = check_packages(root)
    assert report.invalid_fields() == [
        {"package": "finance-budget", "problems": 1, "error_type": "OddError"}
    ]
    assert report.error_types["finance-budget"].isidentifier()
    assert "SECRET-MARKER" not in repr(report)


def test_wrong_packages_without_an_exception_have_no_error_type(doc, write) -> None:
    write(doc, name="broken", text="id: [")
    root = write(doc, name="empty", text="")
    (root / "no-file").mkdir()
    report = check_packages(root)
    assert report.error_types == {}
    assert [sorted(fields) for fields in report.invalid_fields()] == [["package", "problems"]] * 3


def test_schema_reasons_are_cut_short(doc, write, capsys) -> None:
    doc["title"] = ["가" * 5000]
    code, out, _ = run(capsys, str(write(doc)), "--tools-dir", str(TOOLS_DIR))
    assert code == 1 and len(out) < 500 and "(줄임)" in out


def test_invisible_department_value_fails_the_command_and_the_service(doc, write, capsys) -> None:
    """부서의 값에 한글 채움 글자(U+3164)를 붙인 패키지는 틀린 패키지다."""
    doc["dimensions"]["department"]["values"].append("영업1팀\u3164")
    root = write(doc)
    assert "영업1팀\u3164".encode() in (root / "finance-budget/package.yaml").read_bytes()
    code, out, err = run(capsys, str(root), "--tools-dir", str(TOOLS_DIR))
    assert (code, err) == (1, "")
    assert out.splitlines() == [
        "finance-budget/package.yaml: dimensions.department.values[5]: "
        "글에 보이지 않는 글자가 있다(contracts/context/README.md의 검사 규칙 1): U+3164"
    ]
    with pytest.raises(InvalidPackagesError) as caught:
        load_packages(root)
    assert caught.value.report.problem_counts() == {"finance-budget": 1}


def test_link_to_another_file_does_not_print_its_text(doc, write, tmp_path: Path, capsys) -> None:
    """package.yaml이 다른 파일을 가리키는 링크여도, 객체가 아닌 그 파일의 글은 출력에 없다."""
    secret = tmp_path / "env"
    secret.write_text("SECRET_KEY=abc123\nTOKEN=xyz789\n", encoding="utf-8")
    root = write(doc)
    (root / "linked").mkdir()
    (root / "linked/package.yaml").symlink_to(secret)
    code, out, err = run(capsys, str(root), "--tools-dir", str(TOOLS_DIR))
    assert (code, err) == (1, "")
    assert out == "linked/package.yaml: 맨 위: 형식에 맞지 않는다: 맨 위의 값이 객체가 아니다\n"
