"""make check-integration이 시험에 넘겨주는 것을 확인한다."""

import json
import os
import subprocess
from pathlib import Path

import psycopg
import pytest

pytestmark = pytest.mark.integration

PINNED = Path(__file__).resolve().parents[1] / "agentgateway.env"


def test_database_is_reachable_and_empty() -> None:
    with psycopg.connect(os.environ["TEST_DATABASE_ADMIN_URL"]) as connection:
        row = connection.execute(
            "select rolsuper, current_setting('server_version_num')::int / 10000"
            " from pg_roles where rolname = current_user"
        ).fetchone()
        schemas = connection.execute(
            "select nspname from pg_namespace"
            " where nspname !~ '^pg_' and nspname <> 'information_schema'"
        ).fetchall()
    assert row == (True, 18)
    assert schemas == [("public",)]


def test_gateway_binary_is_the_pinned_version() -> None:
    settings = dict(
        line.split("=", 1)
        for line in PINNED.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    output = subprocess.run(
        [os.environ["AGENTGATEWAY_BIN"], "--version"], capture_output=True, text=True, check=True
    ).stdout
    assert json.loads(output)["version"] == settings["AGENTGATEWAY_VERSION"]
