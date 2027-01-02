"""DB 없이 실행 서비스의 설정, 시작 실패, 잠금의 키, 답의 모양을 확인한다."""

import copy
import json
import os
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, cast

import psycopg
import pytest
import yaml
from expense_ledger import ledger
from expense_ledger.config import ConfigError
from expense_ledger.writer import config, store

ROOT = Path(__file__).resolve().parents[4]
PACKAGES = ROOT / "packages/context"
SOURCE = Path(ledger.__file__).parent
URL = "postgresql://writer:secret-4f1a@127.0.0.1:1/ledger"
ENV = {
    "LEDGER_CREDENTIALS_SOURCE": "env",
    "LEDGER_WRITER_DATABASE_URL": URL,
    "CONTEXT_PACKAGE": "finance-budget",
}


def test_settings() -> None:
    settings = config.load(ENV)
    assert settings.database_url is not None and settings.vault is None
    assert settings.database_url.get_secret_value() == URL
    assert "secret-4f1a" not in repr(settings)
    assert (settings.context_packages_dir, settings.context_package) == (
        "packages/context",
        "finance-budget",
    )
    assert settings.pause is None
    paused = config.load(
        {**ENV, "TEST_WRITER_PAUSE": "before_commit", "TEST_WRITER_PAUSE_SECONDS": "1.5"}
    )
    assert (paused.pause, paused.pause_seconds) == ("before_commit", 1.5)


@pytest.mark.parametrize(
    ("changes", "invalid"),
    [
        ({"LEDGER_WRITER_DATABASE_URL": ""}, ["LEDGER_WRITER_DATABASE_URL"]),
        ({"LEDGER_WRITER_DATABASE_URL": "postgresql://[::1"}, ["LEDGER_WRITER_DATABASE_URL"]),
        ({"CONTEXT_PACKAGE": ""}, ["CONTEXT_PACKAGE"]),
        ({"TEST_WRITER_PAUSE": "before_execute"}, ["TEST_WRITER_PAUSE_SECONDS"]),
        (
            {"TEST_WRITER_PAUSE": "sometimes", "TEST_WRITER_PAUSE_SECONDS": "1"},
            ["TEST_WRITER_PAUSE"],
        ),
        (
            {"TEST_WRITER_PAUSE": "after_commit", "TEST_WRITER_PAUSE_SECONDS": "0"},
            ["TEST_WRITER_PAUSE_SECONDS"],
        ),
        (
            {"TEST_WRITER_PAUSE": "after_commit", "TEST_WRITER_PAUSE_SECONDS": "inf"},
            ["TEST_WRITER_PAUSE_SECONDS"],
        ),
        (
            {"TEST_WRITER_PAUSE": "after_commit", "TEST_WRITER_PAUSE_SECONDS": "301"},
            ["TEST_WRITER_PAUSE_SECONDS"],
        ),
    ],
)
def test_invalid_settings_name_the_variable(changes: dict[str, str], invalid: list[str]) -> None:
    with pytest.raises(ConfigError) as raised:
        config.load({**ENV, **changes})
    assert raised.value.variables == invalid
    assert "secret-4f1a" not in str(raised.value)


def test_other_database_urls_are_not_read() -> None:
    # 원장 MCP 서버의 주소를 주어도 쓰지 않는다. 쓰기 역할의 주소가 없으면 뜨지 않는다.
    others = {"LEDGER_DATABASE_URL": URL, "LEDGER_INTAKE_DATABASE_URL": URL}
    with pytest.raises(ConfigError) as raised:
        config.load({**ENV, "LEDGER_WRITER_DATABASE_URL": "", **others})
    assert raised.value.variables == ["LEDGER_WRITER_DATABASE_URL"]


def _start(directory: Path, **env: str) -> tuple[int, list[dict[str, Any]]]:
    done = subprocess.run(
        [sys.executable, "-m", "expense_ledger.writer", "--port", "1"],
        cwd=directory,
        env={"PATH": os.environ["PATH"], "CONTEXT_PACKAGES_DIR": str(PACKAGES), **ENV, **env},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.stderr == ""
    assert "secret-4f1a" not in done.stdout
    return done.returncode, [json.loads(line) for line in done.stdout.splitlines()]


@pytest.mark.parametrize(
    ("env", "variable"),
    [
        ({"LEDGER_WRITER_DATABASE_URL": ""}, "LEDGER_WRITER_DATABASE_URL"),
        ({"CONTEXT_PACKAGE": "no-such-package"}, "CONTEXT_PACKAGE"),
        ({"CONTEXT_PACKAGES_DIR": "/nonexistent"}, "CONTEXT_PACKAGES_DIR"),
        ({"TEST_WRITER_PAUSE": "always"}, "TEST_WRITER_PAUSE"),
    ],
)
def test_does_not_start_without_its_settings(
    tmp_path: Path, env: dict[str, str], variable: str
) -> None:
    code, lines = _start(tmp_path, **env)
    assert code == 1
    assert variable in [line["variable"] for line in lines if line["event"] == "config.invalid"]
    assert {line["service"] for line in lines} == {"expense-ledger-writer"}
    assert all(line["level"] == "error" for line in lines)


def _copied_package(directory: Path, change: Any) -> Path:
    packages = directory / "packages"
    shutil.copytree(PACKAGES, packages)
    path = packages / "finance-budget/package.yaml"
    document = yaml.safe_load(path.read_text("utf-8"))
    change(document)
    path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")
    return packages


def test_does_not_start_with_a_broken_package(tmp_path: Path) -> None:
    packages = _copied_package(tmp_path, lambda document: document.pop("metrics"))
    code, lines = _start(tmp_path, CONTEXT_PACKAGES_DIR=str(packages))
    assert code == 1
    assert [line["event"] for line in lines] == ["context.invalid"]


@pytest.mark.parametrize("count", [0, 2])
def test_does_not_start_without_one_baseline_clause(tmp_path: Path, count: int) -> None:
    """실행할 때 다시 볼 기준 지표가 계약에 없으면 잔액을 보지 않고 실행하게 된다. 뜨지 않는다.

    둘이면 어느 것을 볼지 정할 수 없다. 아무거나 골라 쓰지 않는다.
    """

    def change(document: dict[str, Any]) -> None:
        for contract in document["contracts"].values():
            clauses = contract["clauses"]
            [found] = [clause for clause in clauses if clause["check"] == "metric_at_least"]
            clauses.remove(found)
            for number in range(count):
                # 같은 것을 두 번 넣으면 YAML의 별칭이 되고 패키지의 검사가 먼저 막는다.
                clauses.append(copy.deepcopy(found) | {"key": f"{found['key']}_{number}"})

    packages = _copied_package(tmp_path, change)
    code, lines = _start(tmp_path, CONTEXT_PACKAGES_DIR=str(packages))
    assert code == 1
    # 패키지로는 맞아서 읽혔다. 막은 것은 기준 지표의 수다.
    assert [line["event"] for line in lines] == ["context.loaded", "context.invalid"]


def test_lock_key_is_stable() -> None:
    """키가 달라지면 같은 칸의 실행이 서로를 기다리지 않는다. 값을 고정해 둔다."""
    cell = ("영업2팀", "국내출장비", "2026-Q4")
    key = store.lock_key(cell)
    assert key == store.lock_key(cell)
    assert -(2**63) <= key < 2**63
    assert key == 2713515491974735567
    others = [
        ("영업3팀", "국내출장비", "2026-Q4"),
        ("영업2팀", "해외출장비", "2026-Q4"),
        ("영업2팀", "국내출장비", "2026-Q3"),
        # 이어 붙이면 같은 글이 되는 칸도 키가 다르다.
        ("영업2팀국내출장비", "", "2026-Q4"),
        ("영업2", "팀국내출장비", "2026-Q4"),
    ]
    assert len({key, *(store.lock_key(other) for other in others)}) == 6


def test_shown_request_has_zoned_times_and_plain_uuids() -> None:
    seoul = timezone(timedelta(hours=9))
    identifiers = {name: uuid.uuid4() for name in ("session_id", "run_id", "call_id")}
    row: dict[str, Any] = dict.fromkeys(store.FIELDS) | identifiers
    row |= {
        "requested_at": datetime(2026, 12, 30, 10, 0, 0, 123000, tzinfo=seoul),
        "decided_at": None,
        "decision_id": uuid.UUID("0F8FAD5B-D9CB-469F-A165-70867728950E"),
        "applied": False,
        "finished_at": datetime(2026, 12, 30, 10, 5, tzinfo=seoul),
        "step_id": "답에 싣지 않는 열",
    }
    body = store.shown(row)
    assert list(body) == [*store.FIELDS, "applied"]
    assert body["requested_at"] == "2026-12-30T01:00:00.123000+00:00"
    assert body["decided_at"] is None
    assert body["finished_at"] == "2026-12-30T01:05:00+00:00"
    assert body["decision_id"] == "0f8fad5b-d9cb-469f-a165-70867728950e"
    assert body["session_id"] == str(identifiers["session_id"])
    json.dumps(body)


def test_ledger_server_never_loads_the_writer() -> None:
    """모델의 호출을 받는 프로세스에는 쓰기 역할의 주소를 읽는 코드가 닿지 않는다."""
    probe = (
        "import sys, expense_ledger.__main__, expense_ledger.server\n"
        "print([name for name in sys.modules if name.startswith('expense_ledger.writer')])"
    )
    done = subprocess.run(
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=60, check=True
    )
    assert done.stdout.strip() == "[]"
    reads = [
        path.relative_to(SOURCE).as_posix()
        for path in SOURCE.rglob("*.py")
        if "LEDGER_WRITER_DATABASE_URL" in path.read_text("utf-8")
    ]
    assert reads == ["writer/config.py"]
    for path in SOURCE.glob("*.py"):
        assert "expense_ledger.writer" not in path.read_text("utf-8"), path.name


def test_error_codes_match_the_contract() -> None:
    from expense_ledger.writer import app

    api = yaml.safe_load((ROOT / "contracts/approvals/writer.openapi.yaml").read_text("utf-8"))
    problem = api["components"]["responses"]["Problem"]["content"]["application/problem+json"]
    assert set(app.CODES) == set(problem["schema"]["properties"]["code"]["enum"])
    built = app.create_app(cast("store.Transfers", None))
    paths = {getattr(route, "path", None) for route in built.routes}
    assert paths == set(api["paths"])
    # 승인 창구가 알아보는 거절의 코드와 상태(services/approvals의 ledger.py)와 같다.
    expected = {
        "invalid_request": 400,
        "self_approval": 403,
        "request_not_found": 404,
        "already_decided": 409,
        "ledger_unavailable": 503,
        "credentials_unavailable": 503,
    }
    assert {code: app.CODES[code][0] for code in expected} == expected
    assert app.CODES["internal_error"][0] == 500


@pytest.mark.parametrize(
    ("sqlstate", "certain"),
    [
        ("23514", True),
        ("23505", True),
        ("40001", True),
        ("40P01", True),
        ("40003", False),
        ("57P01", False),
        ("08006", False),
        ("55P03", False),
        (None, False),
    ],
)
def test_only_refusals_count_as_not_committed(sqlstate: str | None, certain: bool) -> None:
    """커밋에서 난 오류 가운데 반영되지 않은 것이 확실한 것만 "바뀐 것이 없다"가 된다."""

    error = type("Refused", (psycopg.Error,), {"sqlstate": sqlstate})()
    assert store._rolled_back(error) is certain
    assert store._rolled_back(OSError()) is False
