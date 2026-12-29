"""서버 프로세스를 띄우고 진짜 PostgreSQL에 PRD 4.4절의 자료를 넣어 확인한다."""

import asyncio
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
from jsonschema import Draft202012Validator
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[4]
CONTRACT = {
    tool["name"]: tool
    for tool in json.loads((ROOT / "contracts/tools/expense-ledger.json").read_text("utf-8"))[
        "tools"
    ]
}
STATUS, EXPENSES, POLICY, TRANSFER = CONTRACT
TEAM1 = {"department": "영업1팀", "expense_item": "국내출장비", "quarter": "2026-Q4"}
TEAM2 = {**TEAM1, "department": "영업2팀"}
REQUEST = {
    "from_department": "영업1팀",
    "to_department": "영업2팀",
    "expense_item": "국내출장비",
    "quarter": "2026-Q4",
    "amount": 1000,
}
MISSING = "부서, 비목, 분기가 모두 일치하는 예산을 찾지 못했다."

BUDGETS = [
    ("영업1팀", "국내출장비", "2026-Q4", 6_000_000),
    ("영업2팀", "국내출장비", "2026-Q4", 6_000_000),
    # 아래는 조회 조건이 하나라도 무시되면 금액이 어긋나게 하는 자료다.
    ("영업1팀", "국내출장비", "2026-Q3", 5_000_000),
    ("영업1팀", "해외출장비", "2026-Q4", 9_000_000),
    ("영업3팀", "국내출장비", "2026-Q4", 1_000_000),  # 지출이 없다
]
TRIPS = [
    ("TR-101", "대전 고객사 방문", *BUDGETS[0][:3], 0),
    ("TR-102", "광주 고객사 방문", *BUDGETS[0][:3], 0),
    ("TR-103", "부산 전시회 단체 출장", *BUDGETS[0][:3], 0),
    ("TR-104", "대구 고객사 방문", *BUDGETS[0][:3], 0),
    ("TR-105", "울산 고객사 방문", *BUDGETS[0][:3], 300_000),
    ("TR-201", "대전 고객사 방문", *BUDGETS[1][:3], 0),
    ("TR-301", "광주 정기 점검", *BUDGETS[2][:3], 70_000),
    ("TR-401", "도쿄 전시회", *BUDGETS[3][:3], 80_000),
]
# 출장, 날짜, 교통, 숙박, 박 수, 식비
SPENDING = [
    ("TR-101", "2026-10-07", 320_000, 200_000, 2, 130_000),
    ("TR-102", "2026-10-21", 460_000, 510_000, 3, 230_000),
    ("TR-103", "2026-11-12", 1_120_000, 1_100_000, 10, 480_000),
    ("TR-104", "2026-12-03", 780_000, 660_000, 6, 460_000),
    ("TR-201", "2026-11-04", 900_000, 700_000, 7, 500_000),
    ("TR-301", "2026-08-05", 100_000, 900_000, 3, 50_000),
    ("TR-401", "2026-11-20", 700_000, 800_000, 2, 90_000),
]


@pytest.fixture(scope="module")
def database_url() -> Iterator[str]:
    """계약의 원장을 넣은 DB와, 읽기만 하는 역할의 접속 주소."""
    admin = os.environ["TEST_DATABASE_ADMIN_URL"]
    name = f"ledger_{secrets.token_hex(4)}"
    password = secrets.token_hex(16)
    identifier = sql.Identifier(name)
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(identifier))
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(identifier, sql.Literal(password))
        )
    try:
        with psycopg.connect(make_conninfo(admin, dbname=name)) as conn:
            conn.execute((ROOT / "contracts/db/ledger.sql").read_bytes())
            fill(conn)
            conn.execute(sql.SQL("GRANT USAGE ON SCHEMA ledger TO {}").format(identifier))
            conn.execute(
                sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA ledger TO {}").format(identifier)
            )
        yield make_conninfo(admin, dbname=name, user=name, password=password)
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(identifier))
            conn.execute(sql.SQL("DROP ROLE {}").format(identifier))


def fill(conn: psycopg.Connection) -> None:
    cursor = conn.cursor()
    cursor.executemany("INSERT INTO ledger.budgets VALUES (%s, %s, %s, %s)", BUDGETS)
    cursor.executemany("INSERT INTO ledger.trips VALUES (%s, %s, %s, %s, %s, %s)", TRIPS)
    rows = []
    for trip, day, transport, lodging, nights, meal in SPENDING:
        rows += [
            (f"{trip}-1", trip, day, "transport", transport, None),
            (f"{trip}-2", trip, day, "lodging", lodging, nights),
            (f"{trip}-3", trip, day, "meal", meal, None),
        ]
    cursor.executemany("INSERT INTO ledger.expenses VALUES (%s, %s, %s, %s, %s, %s)", rows)
    cursor.executemany(
        "INSERT INTO ledger.policies VALUES (%s, %s, 'lodging', %s, %s)",
        [
            ("POL-1", "국내출장비", 120_000, "국내 출장 숙박비는 1인 1박 120,000원 이내"),
            ("POL-2", "해외출장비", 1_000, "다른 비목의 규정"),
        ],
    )


class Server:
    def __init__(self, directory: Path, database_url: str, *args: str, **env: str) -> None:
        self.output = directory / f"log-{secrets.token_hex(4)}"
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}/mcp"
        with open(self.output, "wb") as output:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "expense_ledger", "--port", str(self.port), *args],
                cwd=directory,
                env={"PATH": os.environ["PATH"], "LEDGER_DATABASE_URL": database_url, **env},
                stdout=output,
                stderr=subprocess.STDOUT,
            )

    def __enter__(self) -> "Server":
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and self.process.poll() is None:
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", self.port)) == 0:
                    return self
            time.sleep(0.05)
        self.process.kill()
        raise AssertionError(self.output.read_text("utf-8"))

    def __exit__(self, *_: object) -> None:
        self.process.kill()
        self.process.wait()

    def lines(self) -> list[dict[str, Any]]:
        """모든 줄이 JSON이어야 한다."""
        return [json.loads(line) for line in self.output.read_text("utf-8").splitlines()]

    def received(self) -> list[str]:
        return [line["tool"] for line in self.lines() if line["event"] == "tool.received"]


@asynccontextmanager
async def connect(server: Server, mode: Any = "auto") -> AsyncGenerator[Client]:
    async with (
        create_mcp_http_client() as http,
        Client(
            streamable_http_client(server.url, http_client=http),
            validate_tool_results=False,
            mode=mode,
        ) as client,
    ):
        yield client


async def call(server: Server, tool: str, arguments: Any, mode: Any = "auto") -> Any:
    async with connect(server, mode) as client:
        return await client.call_tool(tool, arguments)


async def read(server: Server, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """성공한 호출의 결과. 계약의 outputSchema에 맞고 글과 같아야 한다."""
    result = await call(server, tool, arguments)
    assert not result.is_error, result.content
    content = result.structured_content
    Draft202012Validator(
        CONTRACT[tool]["outputSchema"], format_checker=Draft202012Validator.FORMAT_CHECKER
    ).validate(content)
    assert json.loads(result.content[0].text) == content
    return content


@pytest.fixture(scope="module")
def shared(database_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    with Server(tmp_path_factory.mktemp("server"), database_url) as server:
        yield server


async def test_tools_match_the_contract(shared: Server) -> None:
    async with connect(shared) as client:
        listed = (await client.list_tools()).tools
    assert [tool.name for tool in listed] == list(CONTRACT)
    for tool in listed:
        agreed = CONTRACT[tool.name]
        assert tool.input_schema == agreed["inputSchema"]
        assert tool.output_schema == agreed["outputSchema"]
        assert tool.description == agreed["description"]


async def test_budget_status(shared: Server) -> None:
    assert await read(shared, STATUS, TEAM1) == {
        "found": True,
        "allocated": 6_000_000,
        "spent": 6_450_000,
        "committed": 300_000,
        "available": -750_000,
        "overspent": 450_000,
    }
    assert (await read(shared, STATUS, TEAM2))["available"] == 3_900_000


async def test_expenses(shared: Server) -> None:
    listed = await read(shared, EXPENSES, TEAM1)
    assert listed["total"] == 6_450_000
    assert [(trip["trip_id"], trip["total"]) for trip in listed["trips"]] == [
        ("TR-103", 2_700_000),
        ("TR-104", 1_900_000),
        ("TR-102", 1_200_000),
        ("TR-101", 650_000),
    ]
    order = [f"{trip}-{n}" for trip in ("TR-101", "TR-102", "TR-103", "TR-104") for n in (1, 2, 3)]
    assert [expense["expense_id"] for expense in listed["expenses"]] == order
    assert listed["expenses"][1] == {
        "expense_id": "TR-101-2",
        "trip_id": "TR-101",
        "spent_on": "2026-10-07",
        "category": "lodging",
        "amount": 200_000,
        "nights": 2,
    }


async def test_policy(shared: Server) -> None:
    checked = await read(shared, POLICY, TEAM1)
    assert checked["checked_count"] == 4
    assert [policy["policy_id"] for policy in checked["policies"]] == ["POL-1"]
    assert checked["violations"] == [
        {
            "expense_id": "TR-102-2",
            "trip_id": "TR-102",
            "trip_name": "광주 고객사 방문",
            "policy_id": "POL-1",
            "nights": 3,
            "amount": 510_000,
            "unit_amount": 170_000,
            "unit_limit": 120_000,
            "excess_amount": 150_000,
        }
    ]
    assert (await read(shared, POLICY, TEAM2))["violations"] == []


async def test_other_quarter_and_item_are_separate(shared: Server) -> None:
    quarter = await read(shared, STATUS, {**TEAM1, "quarter": "2026-Q3"})
    assert (quarter["spent"], quarter["committed"]) == (1_050_000, 70_000)
    item = await read(shared, STATUS, {**TEAM1, "expense_item": "해외출장비"})
    assert (item["spent"], item["committed"]) == (1_590_000, 80_000)


@pytest.mark.parametrize("tool", [STATUS, EXPENSES, POLICY])
async def test_missing_budget_has_no_amounts(shared: Server, tool: str) -> None:
    missing = {"found": False, "message": MISSING}
    for change in (
        {"department": "영업9팀"},
        {"department": "영업"},
        {"department": "영업1팀 "},
        {"department": "%"},
        {"department": "' OR '1'='1"},
        {"expense_item": "접대비"},
        {"quarter": "2025-Q4"},
    ):
        assert await read(shared, tool, {**TEAM1, **change}) == missing, change


async def test_budget_without_expenses_is_found(shared: Server) -> None:
    team3 = {**TEAM1, "department": "영업3팀"}
    status = await read(shared, STATUS, team3)
    assert (status["found"], status["spent"], status["available"]) == (True, 0, 1_000_000)
    empty = {"found": True, "total": 0, "trips": [], "expenses": []}
    assert await read(shared, EXPENSES, team3) == empty
    checked = await read(shared, POLICY, team3)
    assert (checked["checked_count"], checked["violations"]) == (0, [])


async def test_transfer_only_leaves_a_record(database_url: str, tmp_path: Path) -> None:
    # DB에 닿지 못해도 된다. 데이터를 건드리지 않는다.
    with Server(tmp_path, "postgresql://nobody@127.0.0.1:1/none") as server:
        assert await read(server, TRANSFER, REQUEST) == {"recorded": True}
        assert server.received() == [TRANSFER]


@pytest.mark.parametrize("mode", ["auto", "legacy"])
async def test_every_call_is_counted_before_validation(
    database_url: str, tmp_path: Path, mode: str
) -> None:
    rejected: list[tuple[str, Any]] = [
        (STATUS, {**TEAM1, "user": "SECRET"}),
        (EXPENSES, {"department": "SECRET"}),
        (POLICY, {**TEAM1, "quarter": "2026년 4분기"}),
        (STATUS, {**TEAM1, "department": "SECRET\0"}),
        (TRANSFER, {**REQUEST, "amount": 0}),
        (STATUS, None),
    ]
    with Server(tmp_path, database_url) as server:
        for count, (tool, arguments) in enumerate(rejected, start=1):
            result = await call(server, tool, arguments, mode)
            assert result.is_error and result.structured_content is None, arguments
            assert "SECRET" not in result.content[0].text
            assert len(server.received()) == count
        assert server.received() == [tool for tool, _ in rejected]
        async with connect(server, mode) as client:
            with pytest.raises(MCPError, match="그런 도구가 없다"):
                await client.call_tool("SECRET", {})
        assert server.received()[-1] == "unknown"
        assert "tool.failed" not in [line["event"] for line in server.lines()]
        assert "SECRET" not in server.output.read_text("utf-8")


async def test_malformed_arguments_are_counted(database_url: str, tmp_path: Path) -> None:
    """SDK가 도구 함수를 부르기 전에 거르는 요청도 남는다."""
    body = {"name": STATUS, "arguments": "SECRET"}
    with Server(tmp_path, database_url) as server:
        response = httpx.post(
            server.url,
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": body},
            headers={"Accept": "application/json, text/event-stream"},
            trust_env=False,
        )
        assert "error" in response.text
        assert server.received() == [STATUS]


async def test_only_the_chosen_tool_is_delayed_after_the_log(
    database_url: str, tmp_path: Path
) -> None:
    delay = {"TEST_DELAY_TOOL": EXPENSES, "TEST_DELAY_SECONDS": "30"}
    with Server(tmp_path, database_url, **delay) as server:
        started = time.monotonic()
        await read(server, STATUS, TEAM1)
        assert time.monotonic() - started < 10
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(2):
                await call(server, EXPENSES, TEAM1)
        assert server.received() == [STATUS, EXPENSES]


@pytest.mark.parametrize("broken", ["password", "port", "table"])
async def test_database_failure_reveals_nothing(
    database_url: str, tmp_path: Path, broken: str
) -> None:
    changes: dict[str, dict[str, Any]] = {
        "password": {"password": "SECRET-PASSWORD"},
        "port": {"port": 1, "password": "SECRET-PASSWORD"},
        "table": {"dbname": "postgres"},
    }
    url = make_conninfo(database_url, **changes[broken])
    role = conninfo_to_dict(url)["user"]
    with Server(tmp_path, url) as server:
        result = await call(server, STATUS, TEAM1)
        assert result.is_error and result.structured_content is None
        assert result.content[0].text == ("지출 원장을 조회하지 못했다. 자료가 없다는 뜻이 아니다.")
        [failed] = [line for line in server.lines() if line["event"] == "tool.failed"]
        assert (failed["level"], failed["tool"]) == ("error", STATUS)
        assert failed["error_type"] and failed["error_at"]
        output = server.output.read_text("utf-8")
        for secret in ("SECRET-PASSWORD", str(role), "127.0.0.1:1", "SELECT", "영업1팀"):
            assert secret not in output


async def test_recovers_when_connections_are_cut(database_url: str, tmp_path: Path) -> None:
    with Server(tmp_path, database_url) as server:
        await read(server, STATUS, TEAM1)
        user = conninfo_to_dict(database_url)["user"]
        with psycopg.connect(os.environ["TEST_DATABASE_ADMIN_URL"], autocommit=True) as conn:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = %s", (user,)
            )
        assert (await read(server, STATUS, TEAM1))["spent"] == 6_450_000


def test_host_header(shared: Server, database_url: str, tmp_path: Path) -> None:
    """컨테이너에서는 게이트웨이가 부르는 이름을 받고, 루프백에서는 다른 이름을 거부한다."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    headers = {"Accept": "application/json, text/event-stream", "Host": "expense-ledger:9101"}

    def status(server: Server) -> int:
        return httpx.post(server.url, json=body, headers=headers, trust_env=False).status_code

    assert status(shared) == 421
    with Server(tmp_path, database_url, "--host", "0.0.0.0") as opened:
        assert status(opened) == 200


def test_start_and_stop(database_url: str, tmp_path: Path) -> None:
    with Server(tmp_path, database_url) as server:
        taken = Server(tmp_path, database_url, "--port", str(server.port))
        assert taken.process.wait(20) != 0
        assert "startup.failed" in [line["event"] for line in taken.lines()]
        server.process.send_signal(signal.SIGTERM)
        assert server.process.wait(10) == 0
        assert [line["event"] for line in server.lines()] == ["service.started", "service.stopped"]
        for line in server.lines():
            assert line["service"] == "expense-ledger" and line["time"].endswith("Z")

    invalid = Server(tmp_path, "SECRET", TEST_DELAY_TOOL="SECRET")
    assert invalid.process.wait(20) != 0
    names = [(line["event"], line["variable"]) for line in invalid.lines()]
    assert names == [
        ("config.invalid", "LEDGER_DATABASE_URL"),
        ("config.invalid", "TEST_DELAY_TOOL"),
        ("config.invalid", "TEST_DELAY_SECONDS"),
    ]
    assert "SECRET" not in invalid.output.read_text("utf-8")
