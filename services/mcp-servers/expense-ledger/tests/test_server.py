"""서버 프로세스를 띄우고 진짜 PostgreSQL로 확인한다.

M1의 도구는 PRD 4.4절의 자료로, 시맨틱 조회는 db/의 합성 데이터(PRD M2 4.6절의 33칸)로 본다.
"""

import asyncio
import copy
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from collections.abc import AsyncGenerator, Callable, Generator, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any, LiteralString

import httpx
import psycopg
import pytest
import yaml
from aiagenthub_context import load_packages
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
STATUS, EXPENSES, POLICY, METRIC, TRANSFER = CONTRACT
PACKAGES = ROOT / "packages/context"
PACKAGE = load_packages(PACKAGES)["finance-budget"]
CONTEXT = {"package": PACKAGE.id, "version": PACKAGE.version}
# db/가 넣는 합성 데이터. M1의 6칸과 M2의 27칸이다.
SEEDS = [ROOT / "db/src/aiagenthub_db" / name for name in ("seed.sql", "seed_m2.sql")]
Q1 = {"organization": "영업본부", "expense_scope": "출장비", "year": 2026, "period": "하반기"}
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

MARKER = "예외의-글-41c7"
# 시험 안의 가짜. 띄우는 프로세스에서만 라이브러리가 {PACKAGE.id}를 읽다 예외를 내게 한다.
EXPLODING_LIBRARY = f"""
from aiagenthub_context import loader

_checked = loader.validate_document


def _explode(doc, **kwargs):
    if kwargs["directory_name"] == "{PACKAGE.id}":
        raise LookupError("{MARKER} " + repr(doc))
    return _checked(doc, **kwargs)


loader.validate_document = _explode
"""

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


@contextmanager
def ledger_database(fill: Callable[[psycopg.Connection], None]) -> Generator[str]:
    """계약의 원장을 만들어 자료를 넣은 DB와, 읽기만 하는 역할의 접속 주소."""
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


@pytest.fixture(scope="module")
def database_url() -> Iterator[str]:
    with ledger_database(fill) as url:
        yield url


def fill_seeds(conn: psycopg.Connection) -> None:
    for seed in SEEDS:
        conn.execute(seed.read_bytes())


@pytest.fixture(scope="module")
def seeded_url() -> Iterator[str]:
    with ledger_database(fill_seeds) as url:
        yield url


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
                env={
                    "PATH": os.environ["PATH"],
                    "LEDGER_DATABASE_URL": database_url,
                    "CONTEXT_PACKAGES_DIR": str(PACKAGES),
                    "CONTEXT_PACKAGE": PACKAGE.id,
                    **env,
                },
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
    # 값은 M1 그대로다(PRD M2의 Q8). 무엇으로 계산했는지가 더해졌다.
    assert await read(shared, STATUS, TEAM1) == {
        "found": True,
        "allocated": 6_000_000,
        "spent": 6_450_000,
        "committed": 300_000,
        "available": -750_000,
        "overspent": 450_000,
        "definitions": [
            PACKAGE.stamp(f"metric.{key}")
            for key in ("allocated", "spent", "committed", "available_balance", "overspent")
        ],
        "context": CONTEXT,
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
        (METRIC, {"metric": "잔액", **Q1, "sql": "SECRET"}),
        (METRIC, {"metric": "잔액", **Q1, "year": "SECRET"}),
        (METRIC, {"metric": "잔액", **Q1, "group_by": "SECRET"}),
        (METRIC, {"metric": "SECRET" * 9, **Q1}),
        (METRIC, {"metric": "잔액", **Q1, "period": ""}),
        (METRIC, {"metric": "SECRET", "organization": "영업본부"}),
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
        for tool, arguments in ((STATUS, TEAM1), (METRIC, {"metric": "잔액", **Q1})):
            result = await call(server, tool, arguments)
            assert result.is_error and result.structured_content is None
            assert result.content[0].text == (
                "지출 원장을 조회하지 못했다. 자료가 없다는 뜻이 아니다."
            )
        failed = [line for line in server.lines() if line["event"] == "tool.failed"]
        assert [(line["level"], line["tool"]) for line in failed] == [
            ("error", STATUS),
            ("error", METRIC),
        ]
        assert all(line["error_type"] and line["error_at"] for line in failed)
        output = server.output.read_text("utf-8")
        for secret in (
            "SECRET-PASSWORD",
            str(role),
            "127.0.0.1:1",
            "SELECT",
            "영업1팀",
            "영업본부",
        ):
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
        events = [line["event"] for line in server.lines()]
        assert events == ["context.loaded", "service.started", "service.stopped"]
        loaded = server.lines()[0]
        assert (loaded["level"], loaded["package"], loaded["version"]) == (
            "info",
            PACKAGE.id,
            PACKAGE.version,
        )
        for line in server.lines():
            assert line["service"] == "expense-ledger" and line["time"].endswith("Z")

    invalid = Server(tmp_path, "SECRET", TEST_DELAY_TOOL="SECRET", CONTEXT_PACKAGE="")
    assert invalid.process.wait(20) != 0
    names = [(line["event"], line["variable"]) for line in invalid.lines()]
    assert names == [
        ("config.invalid", "LEDGER_DATABASE_URL"),
        ("config.invalid", "CONTEXT_PACKAGE"),
        ("config.invalid", "TEST_DELAY_TOOL"),
        ("config.invalid", "TEST_DELAY_SECONDS"),
    ]
    assert "SECRET" not in invalid.output.read_text("utf-8")


# 여기부터 M2: 시맨틱 조회와 컨텍스트 패키지 (docs/prd/prd-m2.md 4.7절의 값)


@pytest.fixture(scope="module")
def seeded(seeded_url: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    with Server(tmp_path_factory.mktemp("seeded"), seeded_url) as server:
        yield server


def packages_with(directory: Path, change: Callable[[dict[str, Any]], None]) -> str:
    """저장소의 패키지를 고쳐 임시 디렉터리에 쓴다. 코드는 그대로 두고 이것만 바꿔 띄운다."""
    doc = copy.deepcopy(yaml.safe_load((PACKAGES / PACKAGE.id / "package.yaml").read_bytes()))
    change(doc)
    target = directory / "packages" / PACKAGE.id
    target.mkdir(parents=True)
    (target / "package.yaml").write_text(yaml.safe_dump(doc, allow_unicode=True), "utf-8")
    return str(directory / "packages")


async def test_ac_m2_05_one_call_answers_the_scope(seeded_url: str, tmp_path: Path) -> None:
    with Server(tmp_path, seeded_url) as server:
        result = await read(server, METRIC, {"metric": "가용 잔액", "group_by": "department", **Q1})
        assert server.received() == [METRIC]  # MCP 서버가 받은 호출은 1건이다
    assert result == {
        "status": "ok",
        "value": 19_150_000,
        "base": {"allocated": 61_500_000, "spent": 38_750_000, "committed": 3_600_000},
        "metric": {"ref": "metric.available_balance", "label": "가용 잔액", "unit": "krw"},
        "scope": {
            "departments": ["영업1팀", "영업2팀", "영업3팀"],
            "expense_items": ["국내출장비", "해외출장비"],
            "quarters": ["2026-Q3", "2026-Q4"],
            "missing": [],
        },
        "definitions": [
            PACKAGE.stamp(ref)
            for ref in (
                "metric.available_balance",
                "metric.allocated",
                "metric.spent",
                "metric.committed",
                "group.sales_division",
                "group.travel",
                "period.second_half",
            )
        ],
        "context": CONTEXT,
        "breakdown": {
            "by": "department",
            "rows": [
                {
                    "key": "영업1팀",
                    "value": 11_700_000,
                    "base": {"allocated": 26_000_000, "spent": 13_800_000, "committed": 500_000},
                },
                {
                    "key": "영업2팀",
                    "value": 7_950_000,
                    "base": {"allocated": 17_500_000, "spent": 9_550_000, "committed": 0},
                },
                {
                    "key": "영업3팀",
                    "value": -500_000,
                    "base": {"allocated": 18_000_000, "spent": 15_400_000, "committed": 3_100_000},
                },
            ],
        },
    }


async def test_ac_m2_06_rates(seeded: Server) -> None:
    sales = await read(seeded, METRIC, {"metric": "집행률", **Q1})
    assert (sales["value"], sales["metric"]["unit"]) == (63.0, "percent")
    q4 = {"organization": "기술본부", "expense_scope": "교육훈련비", "year": 2026, "period": "Q4"}
    tech = await read(seeded, METRIC, {"metric": "집행률", **q4})
    assert tech["value"] == 82.7
    assert tech["base"] == {"spent": 9_100_000, "allocated": 11_000_000}


async def test_scope_conditions_are_all_applied(seeded: Server) -> None:
    """PRD 4.7절의 틀린 값은 범위 하나를 무시하면 나온다. 범위를 넓혀 물으면 그 값이 나와야 한다."""
    for change, balance in [
        ({}, 19_150_000),
        ({"period": "Q4"}, 11_850_000),
        ({"expense_scope": "국내출장비"}, 7_600_000),
        ({"organization": "영업3팀", "expense_scope": "해외출장비"}, -100_000),
        ({"organization": "영업2팀", "expense_scope": "국내출장비", "period": "Q4"}, 3_900_000),
        ({"organization": "영업3팀", "expense_scope": "해외출장비", "period": "Q4"}, -400_000),
    ]:
        result = await read(seeded, METRIC, {"metric": "잔액", **Q1, **change})
        assert (result["value"], result["metric"]["via"]) == (balance, "term.balance"), change
    # 정수 값의 실수로 온 연도도 같은 해다. 원장에는 2026-Q3의 꼴로만 간다.
    as_float = await read(seeded, METRIC, {"metric": "잔액", **Q1, "year": 2026.0})
    assert (as_float["value"], as_float["scope"]["quarters"]) == (
        19_150_000,
        ["2026-Q3", "2026-Q4"],
    )
    whole = {"organization": "영업본부", "expense_scope": "출장비", "year": 2026}
    assert (await read(seeded, METRIC, {"metric": "잔액", **whole}))["value"] == 21_550_000
    by_quarter = await read(
        seeded,
        METRIC,
        {
            "metric": "잔액",
            "organization": "영업1팀",
            "expense_scope": "국내출장비",
            "year": 2026,
            "group_by": "quarter",
        },
    )
    assert [(row["key"], row["value"]) for row in by_quarter["breakdown"]["rows"]] == [
        ("2026-Q1", 100_000),
        ("2026-Q2", -200_000),
        ("2026-Q3", 4_150_000),
        ("2026-Q4", -750_000),
    ]
    other_year = {**Q1, "organization": "영업1팀", "year": 2025, "period": "Q4"}
    last = await read(seeded, METRIC, {"metric": "편성", **other_year})
    assert (last["value"], len(last["scope"]["missing"])) == (4_500_000, 1)


async def test_ac_m2_09_undefined_not_found_and_missing_cells(seeded: Server) -> None:
    unknown_metric = await read(seeded, METRIC, {"metric": "불용액", **Q1})
    assert (unknown_metric["status"], unknown_metric["undefined"]) == (
        "undefined",
        [{"kind": "metric", "name": "불용액"}],
    )
    unknown_division = await read(
        seeded, METRIC, {"metric": "잔액", **Q1, "organization": "해외사업본부"}
    )
    assert unknown_division["undefined"] == [{"kind": "organization", "name": "해외사업본부"}]
    for result in (unknown_metric, unknown_division):
        assert set(result) == {"status", "message", "undefined", "context"}

    next_year = await read(
        seeded, METRIC, {"metric": "잔액", **Q1, "year": 2027, "period": "상반기"}
    )
    assert next_year["status"] == "not_found"
    assert "value" not in next_year and "base" not in next_year
    assert len(next_year["scope"]["missing"]) == 12

    q6 = await read(seeded, METRIC, {"metric": "잔액", **Q1, "organization": "기술본부"})
    assert (q6["status"], q6["value"]) == ("ok", 5_950_000)
    assert q6["scope"]["missing"] == [
        {"department": "개발2팀", "expense_item": "해외출장비", "quarter": "2026-Q3"},
        {"department": "개발2팀", "expense_item": "해외출장비", "quarter": "2026-Q4"},
    ]


async def test_ac_m2_07_08_values_follow_the_package_without_code_changes(
    seeded_url: str, tmp_path: Path
) -> None:
    def execution_balance(doc: dict[str, Any]) -> None:
        doc["terms"]["balance"]["metric"] = "execution_balance"

    def domestic_only(doc: dict[str, Any]) -> None:
        doc["groups"]["travel"]["members"] = ["국내출장비"]

    asked = {"metric": "잔액", "group_by": "department", **Q1}
    changed = packages_with(tmp_path / "term", execution_balance)
    with Server(tmp_path, seeded_url, CONTEXT_PACKAGES_DIR=changed) as server:
        result = await read(server, METRIC, asked)
        assert result["value"] == 22_750_000
        assert (result["metric"]["ref"], result["metric"]["label"]) == (
            "metric.execution_balance",
            "집행 잔액",
        )
        assert [row["value"] for row in result["breakdown"]["rows"]] == [
            12_200_000,
            7_950_000,
            2_600_000,
        ]
        assert result["context"]["version"] != PACKAGE.version
        [loaded] = [line for line in server.lines() if line["event"] == "context.loaded"]
        assert loaded["version"] == result["context"]["version"]
        # 말의 뜻을 바꿔도 M1의 도구가 돌려주는 값은 그대로다(지표에 묶여 있다).
        assert (await read(server, STATUS, TEAM1))["available"] == -750_000

    changed = packages_with(tmp_path / "group", domestic_only)
    with Server(tmp_path, seeded_url, CONTEXT_PACKAGES_DIR=changed) as server:
        result = await read(server, METRIC, asked)
        assert (result["value"], result["scope"]["expense_items"]) == (7_600_000, ["국내출장비"])


async def test_ac_m2_09_division_by_zero(seeded_url: str, tmp_path: Path) -> None:
    def spent_ratio(doc: dict[str, Any]) -> None:
        doc["metrics"]["execution_rate"]["formula"] = "committed / spent"

    changed = packages_with(tmp_path / "ratio", spent_ratio)
    cell = {"organization": "영업2팀", "expense_scope": "해외출장비", "year": 2026, "period": "Q4"}
    with Server(tmp_path, seeded_url, CONTEXT_PACKAGES_DIR=changed) as server:
        result = await read(server, METRIC, {"metric": "집행률", **cell})
    assert result["status"] == "not_computable"
    assert result["base"] == {"committed": 0, "spent": 0}
    assert "value" not in result


async def test_m1_budget_status_values_on_the_seed(seeded: Server) -> None:
    """PRD M2의 Q8. 패키지의 식으로 계산해도 M1의 칸은 M1의 값이다."""
    status = await read(seeded, STATUS, TEAM1)
    amounts = (6_000_000, 6_450_000, 300_000, -750_000, 450_000)
    assert tuple(status[key] for key in list(status)[1:6]) == amounts
    assert status["context"] == CONTEXT
    assert (await read(seeded, STATUS, TEAM2))["available"] == 3_900_000
    no_cell = {"department": "개발2팀", "expense_item": "해외출장비", "quarter": "2026-Q4"}
    assert await read(seeded, STATUS, no_cell) == {"found": False, "message": MISSING}
    # 묶음의 이름은 M1의 도구에서 풀리지 않는다. 입력은 M1 그대로 칸 하나다.
    assert not (await read(seeded, STATUS, {**TEAM1, "department": "영업본부"}))["found"]


@pytest.mark.parametrize(
    "name",
    [
        "영업본부' OR '1'='1",
        "영업1팀'; DROP TABLE ledger.budgets; --",
        "%",
        "{영업1팀,영업2팀}",
        "a\0b",
    ],
)
async def test_names_never_reach_sql(seeded: Server, tmp_path: Path, name: str) -> None:
    """모델이 보낸 이름은 정의의 이름과 글자를 견줄 뿐이다. 정의에 없으면 원장을 읽지 않는다."""
    for kind in ("metric", "organization", "expense_scope", "period"):
        result = await read(seeded, METRIC, {"metric": "잔액", **Q1, kind: name})
        assert (result["status"], result["undefined"]) == (
            "undefined",
            [{"kind": kind, "name": name}],
        )
    assert (await read(seeded, METRIC, {"metric": "잔액", **Q1}))["value"] == 19_150_000
    # 원장에 닿지 못하는 서버도 같은 답을 한다. 이름으로는 문장을 만들지도 보내지도 않았다.
    with Server(tmp_path, "postgresql://nobody@127.0.0.1:1/none") as offline:
        result = await read(offline, METRIC, {"metric": "잔액", **Q1, "organization": name})
        assert result["status"] == "undefined"
        assert "tool.failed" not in [line["event"] for line in offline.lines()]
        assert name not in offline.output.read_text("utf-8")


def test_duplicate_json_keys_take_the_last_value(seeded: Server) -> None:
    """같은 키가 두 번 든 입력은 뒤의 값으로 읽는다. 검사 서비스(T-044)도 그래야 한다."""
    arguments = (
        '{"metric": "잔액", "organization": "영업1팀", "organization": "영업2팀",'
        ' "expense_scope": "국내출장비", "year": 2026, "period": "Q3", "period": "Q4"}'
    )
    params = '{"name": "ignored", "name": "' + METRIC + '", "arguments": {"metric": "x"}'
    body = (
        '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": '
        + params
        + ', "arguments": '
        + arguments
        + "}}"
    )
    response = httpx.post(
        seeded.url,
        content=body.encode(),
        headers={
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
        trust_env=False,
    )
    [data] = [line[5:] for line in response.text.splitlines() if line.startswith("data:")]
    content = json.loads(data)["result"]["structuredContent"]
    assert (content["status"], content["value"]) == ("ok", 3_900_000)
    assert content["scope"]["departments"] == ["영업2팀"]
    assert content["scope"]["quarters"] == ["2026-Q4"]


def test_unpaired_surrogate_is_a_parse_error_and_not_a_call(tmp_path: Path) -> None:
    """짝 없는 대리 문자가 든 요청은 Parse error다. 도구 호출로 세지 않는다(공통 규칙)."""
    body = (
        '{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "'
        + STATUS
        + '", "arguments": {"department": "\\ud800", "expense_item": "x", "quarter": "x"}}}'
    )
    assert "\\ud800" in body  # JSON의 이스케이프 여섯 글자로 보낸다
    # DB에 닿기 전의 일이라 닿지 않는 주소로 띄운다.
    with Server(tmp_path, "postgresql://nobody@127.0.0.1:1/none") as server:
        response = httpx.post(
            server.url,
            content=body.encode("ascii"),
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            trust_env=False,
        )
        answer = response.json()
        assert answer["error"]["code"] == -32700  # JSON-RPC의 Parse error
        assert "result" not in answer
        assert server.received() == []
        events = [line["event"] for line in server.lines()]
        assert "tool.failed" not in events and "tool.completed" not in events
        # 같은 요청에서 그 글자만 빼면 도구 호출이다. 위에서 세지 않은 까닭이 그 글자다.
        httpx.post(
            server.url,
            content=body.replace("\\ud800", "x").encode("ascii"),
            headers={
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            trust_env=False,
        )
        assert server.received() == [STATUS]


def lines_of_failed_start(directory: Path, **env: str) -> list[dict[str, Any]]:
    server = Server(directory, "postgresql://nobody@127.0.0.1:1/none", **env)
    assert server.process.wait(20) != 0
    lines = server.lines()
    assert "service.started" not in [line["event"] for line in lines]
    assert all(line["level"] == "error" for line in lines)
    return lines


def test_does_not_start_without_a_valid_package(tmp_path: Path) -> None:
    def variables(**env: str) -> list[tuple[str, str]]:
        return [
            (line["event"], line["variable"]) for line in lines_of_failed_start(tmp_path, **env)
        ]

    # 변수가 없다, 그 id의 패키지가 없다, 디렉터리가 없다, 디렉터리에 패키지가 하나도 없다
    (tmp_path / "empty").mkdir()
    assert variables(CONTEXT_PACKAGE="") == [("config.invalid", "CONTEXT_PACKAGE")]
    assert variables(CONTEXT_PACKAGE="SECRET") == [("config.invalid", "CONTEXT_PACKAGE")]
    for directory in ("none", "empty"):
        assert variables(CONTEXT_PACKAGES_DIR=str(tmp_path / directory)) == [
            ("config.invalid", "CONTEXT_PACKAGES_DIR")
        ]

    def invalid(change: Callable[[dict[str, Any]], None], name: str) -> list[dict[str, Any]]:
        changed = packages_with(tmp_path / name, change)
        return lines_of_failed_start(tmp_path, CONTEXT_PACKAGES_DIR=changed)

    def bad_formula(doc: dict[str, Any]) -> None:
        doc["metrics"]["execution_rate"]["formula"] = "__import__('os').system('SECRET')"

    def bad_source(doc: dict[str, Any]) -> None:
        doc["metrics"]["spent"]["source"] = "SECRET FROM ledger.policies"

    def no_tool_metric(doc: dict[str, Any]) -> None:
        doc["metrics"] = {"plan": {**doc["metrics"]["allocated"], "label": "계획"}}
        doc["terms"] = {}
        del doc["contracts"]

    for number, change in enumerate((bad_formula, bad_source, no_tool_metric)):
        [line] = invalid(change, f"invalid-{number}")
        assert (line["event"], line["package"]) == ("context.invalid", PACKAGE.id)
        assert line["problems"] >= 1 and "SECRET" not in json.dumps(line)

    # 쓰는 패키지가 맞아도 디렉터리의 다른 패키지가 틀리면 뜨지 않는다.
    both = Path(packages_with(tmp_path / "both", lambda doc: None))
    (both / "other").mkdir()
    (both / "other" / "package.yaml").write_text("id: other\nSECRET", "utf-8")
    [line] = lines_of_failed_start(tmp_path, CONTEXT_PACKAGES_DIR=str(both))
    assert (line["event"], line["package"], line["problems"]) == ("context.invalid", "other", 1)


def test_unexpected_error_while_reading_leaves_only_its_kind(tmp_path: Path) -> None:
    """읽다 난 예상 밖의 예외는 그 패키지의 context.invalid에 error_type으로만 남는다(T-061)."""
    packages = Path(packages_with(tmp_path / "exploding", lambda doc: None))
    # 형식만 틀린 패키지를 옆에 둔다. 그 줄에는 error_type이 없다.
    (packages / "other").mkdir()
    (packages / "other" / "package.yaml").write_text("id: other\nSECRET: [", "utf-8")
    patch = tmp_path / "patch"
    patch.mkdir()
    (patch / "sitecustomize.py").write_text(EXPLODING_LIBRARY, "utf-8")
    server = Server(
        tmp_path,
        "postgresql://nobody@127.0.0.1:1/none",
        CONTEXT_PACKAGES_DIR=str(packages),
        PYTHONPATH=str(patch),
    )
    assert server.process.wait(20) != 0
    unexpected, wrong = server.lines()
    assert unexpected | {"time": ""} == {
        "time": "",
        "level": "error",
        "service": "expense-ledger",
        "event": "context.invalid",
        "package": PACKAGE.id,
        "problems": 1,
        "error_type": "LookupError",
    }
    assert unexpected["error_type"].isidentifier()
    assert wrong | {"time": ""} == {
        "time": "",
        "level": "error",
        "service": "expense-ledger",
        "event": "context.invalid",
        "package": "other",
        "problems": 1,
    }
    # 예외의 글, 경로, 패키지의 내용은 로그에 없다.
    written = server.output.read_text("utf-8")
    for hidden in (MARKER, str(tmp_path), "SECRET", "잔액", "schema_version", "Traceback"):
        assert hidden not in written


async def test_package_is_read_once_at_start(seeded_url: str, tmp_path: Path) -> None:
    """도는 동안에는 다시 읽지 않는다. 파일을 바꾸거나 지워도 읽어 둔 판으로 답한다."""
    directory = Path(packages_with(tmp_path, lambda doc: None))
    with Server(tmp_path, seeded_url, CONTEXT_PACKAGES_DIR=str(directory)) as server:
        (directory / PACKAGE.id / "package.yaml").unlink()
        result = await read(server, METRIC, {"metric": "잔액", **Q1})
        assert (result["value"], result["context"]) == (19_150_000, CONTEXT)


async def test_result_outside_the_contract_is_not_returned(seeded_url: str, tmp_path: Path) -> None:
    """패키지의 식이 도구의 약속 밖의 값(음수인 편성)을 내면 그 값을 돌려주지 않는다."""

    def negative(doc: dict[str, Any]) -> None:
        allocated = doc["metrics"]["allocated"]
        doc["metrics"]["budget"] = {**allocated, "label": "배정"}
        doc["metrics"]["allocated"] = {
            "label": "편성",
            "description": allocated["description"],
            "kind": "derived",
            "formula": "0 - budget",
        }
        for key in ("available_balance", "execution_balance", "execution_rate", "overspent"):
            formula = doc["metrics"][key]["formula"]
            doc["metrics"][key]["formula"] = formula.replace("allocated", "budget")

    changed = packages_with(tmp_path / "negative", negative)
    with Server(tmp_path, seeded_url, CONTEXT_PACKAGES_DIR=changed) as server:
        result = await call(server, STATUS, TEAM1)
        assert result.is_error and result.structured_content is None
        assert "6" not in result.content[0].text
        [failed] = [line for line in server.lines() if line["event"] == "tool.failed"]
        assert (failed["tool"], failed["error_type"]) == (STATUS, "OutputMismatch")
        # 같은 패키지로도 시맨틱 조회는 약속 안이다.
        assert (await read(server, METRIC, {"metric": "편성", **Q1}))["value"] == -61_500_000


async def test_budget_status_division_by_zero_is_an_error(seeded_url: str, tmp_path: Path) -> None:
    """get_budget_status의 출력에는 값이 없는 자리가 없다. 0으로 나누면 값 없이 오류로 끝난다."""

    def divide(doc: dict[str, Any]) -> None:
        doc["metrics"]["overspent"]["formula"] = "spent / (allocated - allocated)"

    changed = packages_with(tmp_path / "divide", divide)
    with Server(tmp_path, seeded_url, CONTEXT_PACKAGES_DIR=changed) as server:
        result = await call(server, STATUS, TEAM1)
        assert result.is_error and result.structured_content is None
        [failed] = [line for line in server.lines() if line["event"] == "tool.failed"]
        assert (failed["tool"], failed["error_type"]) == (STATUS, "NotComputable")


# 여기부터 M3: 실행된 전용이 편성에 보인다 (docs/prd/prd-m3.md 4.6절의 T1)

TEAM3 = {**TEAM1, "department": "영업3팀"}
TEAM3_CELL = {
    "organization": "영업3팀",
    "expense_scope": "국내출장비",
    "year": 2026,
    "period": "Q4",
}
T1_REQUEST = (
    "INSERT INTO ledger.transfer_requests (request_id, session_id, step_id, run_id, call_id,"
    " requested_by, agent, from_department, to_department, expense_item, quarter, amount,"
    " available_at_intake, contract_package, contract_version) VALUES (%s, gen_random_uuid(),"
    " gen_random_uuid(), gen_random_uuid(), gen_random_uuid(), 'fin-kim', 'expense-agent',"
    " '영업2팀', '영업3팀', '국내출장비', '2026-Q4', 500000, 3900000, %s, %s)"
)
# 실행 서비스가 하는 차례: 승인을 적고, 한 트랜잭션에서 전용의 줄을 넣고 실행됨으로 바꾼다.
T1_EXECUTE: list[LiteralString] = [
    "UPDATE ledger.transfer_requests SET status = 'approved', decided_by = 'lead-park',"
    " decided_at = now(), decision_id = gen_random_uuid() WHERE request_id = %s",
    "INSERT INTO ledger.transfers SELECT request_id, from_department, to_department,"
    " expense_item, quarter, amount, 3900000, contract_version"
    " FROM ledger.transfer_requests WHERE request_id = %s",
    "UPDATE ledger.transfer_requests SET status = 'executed', finished_at = now()"
    " WHERE request_id = %s",
]


async def test_executed_transfers_move_the_allocation(tmp_path: Path) -> None:
    """AC-M3-02와 AC-M3-22의 값. 전용이 없으면 M2의 값이고, 실행된 전용만큼 두 칸이 늘고 준다."""
    admin = os.environ["TEST_DATABASE_ADMIN_URL"]
    half = {**Q1, "group_by": "department"}

    async def values(server: Server) -> dict[str, Any]:
        return {
            "team2": await read(server, STATUS, TEAM2),
            "team3": await read(server, STATUS, TEAM3),
            "allocated": await read(server, METRIC, {"metric": "편성", **half}),
            "available": await read(server, METRIC, {"metric": "가용 잔액", **half}),
            "rate": await read(server, METRIC, {"metric": "집행률", **TEAM3_CELL}),
        }

    def amounts(status: dict[str, Any]) -> tuple[int, ...]:
        return tuple(status[key] for key in ("allocated", "spent", "committed", "available"))

    with (
        ledger_database(fill_seeds) as url,
        ledger_database(fill_seeds) as untouched_url,
        Server(tmp_path, url) as server,
        Server(tmp_path, untouched_url) as untouched,
    ):
        start = await values(server)
        assert amounts(start["team2"]) == (6_000_000, 2_100_000, 0, 3_900_000)
        assert amounts(start["team3"]) == (4_000_000, 3_600_000, 900_000, -500_000)
        assert start["available"]["value"] == 19_150_000
        assert start["rate"]["value"] == 90.0

        database = make_conninfo(admin, dbname=conninfo_to_dict(url)["dbname"])
        with psycopg.connect(database) as conn:
            for request in ("TRQ-00000001", "TRQ-00000002"):
                conn.execute(T1_REQUEST, (request, PACKAGE.id, PACKAGE.version))
        # 기다리는 신청은 어느 값에도 들어가지 않는다.
        assert await values(server) == start

        with psycopg.connect(database) as conn:
            for statement in T1_EXECUTE:
                conn.execute(statement, ("TRQ-00000001",))
        after = await values(server)
        assert amounts(after["team2"]) == (5_500_000, 2_100_000, 0, 3_400_000)
        assert amounts(after["team3"]) == (4_500_000, 3_600_000, 900_000, 0)
        # 본부 안에서 옮긴 것이라 본부의 합은 그대로다. 한 칸만 바뀌면 이 값이 어긋난다.
        assert after["allocated"]["value"] == start["allocated"]["value"]
        assert after["available"]["value"] == 19_150_000
        assert after["rate"]["value"] == 80.0
        rows = after["available"]["breakdown"]["rows"]
        assert [(row["key"], row["value"]) for row in rows] == [
            ("영업1팀", 11_700_000),
            ("영업2팀", 7_450_000),
            ("영업3팀", 0),
        ]
        # 전용이 없는 원장의 값은 이 변경 앞과 같다. 같은 자료의 다른 DB가 내는 값과 견준다.
        assert await values(untouched) == start

        with psycopg.connect(database) as conn:
            conn.execute("TRUNCATE ledger.transfers, ledger.transfer_requests")
        assert await values(server) == start
