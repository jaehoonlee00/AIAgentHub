"""가짜 하네스와 진짜 PostgreSQL로 진입 API 전체를 확인한다."""

import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from typing import Any, LiteralString
from uuid import uuid4

import httpx
import jwt
import psycopg
import pytest
import yaml
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from jsonschema import Draft202012Validator
from jwt.algorithms import RSAAlgorithm
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.errors import InsufficientPrivilege

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
OPENAPI = yaml.safe_load((ROOT / "contracts/api/openapi.yaml").read_text("utf-8"))
EVENT = json.loads((ROOT / "contracts/harness/event.schema.json").read_text("utf-8"))
TOKEN = json.loads((ROOT / "contracts/gateway/token.schema.json").read_text("utf-8"))
SESSIONS = "/v1/sessions"
SESSION = "/v1/sessions/{session_id}"
FULL_RUN = [
    "message.user",
    "run.started",
    "tool.started",
    "tool.completed",
    "message.assistant",
    "run.completed",
]


def validate(instance: Any, schema: dict[str, Any]) -> None:
    checker = Draft202012Validator.FORMAT_CHECKER
    Draft202012Validator(schema, format_checker=checker).validate(instance)


class Server:
    """진입 API 프로세스 하나. 죽였다가 같은 DB로 다시 띄울 수 있다."""

    def __init__(
        self,
        directory: Path,
        database_url: str,
        admin_url: str,
        settings: dict[str, str] | None = None,
    ) -> None:
        self.directory = directory
        self.admin_url = admin_url
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.pem = self.key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        (directory / "key.pem").write_bytes(self.pem)
        # 시험의 이름을 요청의 헤더로 바꾸는 법. 로그인 방식의 시험이 바꿔 낀다.
        self.identify = lambda user: {"X-User-Id": user}
        self.env = {
            "PATH": os.environ["PATH"],
            "DATABASE_URL": database_url,
            "TOOL_TOKEN_PRIVATE_KEY_FILE": str(directory / "key.pem"),
            "IDENTITY_MODE": "header",
            **(settings or {}),
        }
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.client = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=20)
        self.start()

    def start(self) -> None:
        with open(self.directory / "log", "ab") as log:
            self.process = subprocess.Popen(
                [sys.executable, Path(__file__).with_name("fake_server.py"), str(self.port)],
                cwd=self.directory,
                env=self.env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and self.process.poll() is None:
            try:
                if self.client.get("/healthz").status_code == 200:
                    return
            except httpx.TransportError:
                time.sleep(0.05)
        self.process.kill()
        raise AssertionError(self.log())

    def stop(self, number: int) -> int:
        self.process.send_signal(number)
        return self.process.wait(timeout=15)

    def log(self) -> str:
        return (self.directory / "log").read_text("utf-8")

    def call(
        self, method: str, path: str, *, user: str | None = "finance-01", **options: Any
    ) -> httpx.Response:
        """요청을 보내고, 응답이 OpenAPI에 적힌 상태와 형식인지 확인한다."""
        session_id = options.pop("session_id", None)
        headers = {**(self.identify(user) if user else {}), **options.pop("headers", {})}
        response = self.client.request(
            method, path.replace("{session_id}", str(session_id)), headers=headers, **options
        )
        operation = OPENAPI["paths"].get(path, {}).get(method.lower())
        if operation is None or response.status_code == 500:  # 명세 밖의 경로, 공통 오류
            declared = OPENAPI["components"]["responses"]["Problem"]
        else:
            declared = operation["responses"][str(response.status_code)]
            if "$ref" in declared:
                declared = OPENAPI["components"]["responses"][declared["$ref"].split("/")[-1]]
        media_type = response.headers.get("content-type", "").split(";")[0]
        schema = declared["content"][media_type]["schema"]
        if media_type.endswith("json"):
            validate(response.json(), {**schema, "components": OPENAPI["components"]})
        return response

    def ask(self, message: str, **options: Any) -> str:
        response = self.call("POST", "/v1/sessions", json={"message": message}, **options)
        assert response.status_code == 202, response.text
        return response.json()["session_id"]

    def session(self, session_id: str, **options: Any) -> dict[str, Any]:
        return self.call("GET", SESSION, session_id=session_id, **options).json()

    def events(
        self, session_id: str, after: int | None = None, user: str = "finance-01"
    ) -> list[dict[str, Any]]:
        """스트림이 닫힐 때까지 읽는다. 끝난 실행이면 저장된 것, 아니면 끝날 때까지다."""
        headers = {} if after is None else {"Last-Event-ID": str(after)}
        response = self.call(
            "GET", SESSION + "/events", user=user, session_id=session_id, headers=headers
        )
        assert response.status_code == 200
        return parse(response.text)

    def wait_for(self, session_id: str, type: str, user: str = "x") -> None:
        """도는 실행이 그 이벤트를 저장할 때까지 기다린다."""
        with self.client.stream(
            "GET", f"/v1/sessions/{session_id}/events", headers=self.identify(user)
        ) as response:
            for line in response.iter_lines():
                if line == f"event: {type}":
                    return
        raise AssertionError(f"{type}이(가) 오지 않았다")

    def release(self, session_id: str) -> None:
        (self.directory / f"release-{session_id}").touch()

    def requests(self, session_id: str) -> list[dict[str, Any]]:
        lines = (self.directory / "requests.jsonl").read_text("utf-8").splitlines()
        return [r for r in map(json.loads, lines) if r["session_id"] == session_id]


def parse(stream: str) -> list[dict[str, Any]]:
    events = []
    for block in stream.split("\n\n"):
        if not block or block.startswith(":"):
            continue
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        assert list(fields) == ["id", "event", "data"]
        event = json.loads(fields["data"])
        validate(event, EVENT)
        assert (fields["id"], fields["event"]) == (str(event["seq"]), event["type"])
        events.append(event)
    return events


def types(events: list[dict[str, Any]]) -> list[str]:
    return [event["type"] for event in events]


@dataclass
class Database:
    """접속 주소 둘. pytest가 실패한 시험의 픽스처 값을 찍으므로 비밀번호를 repr에서 뺀다."""

    url: str = field(repr=False)  # 진입 API가 쓰는 runtime 역할
    admin_url: str = field(repr=False)


@pytest.fixture
def database() -> Iterator[Database]:
    """준비 명령을 돌린 새 DB.

    권한을 여기서 따로 주지 않는다. 진입 API가 실제로 갖는 권한으로 시험하려는 것이다.
    """
    server_url = os.environ["TEST_DATABASE_ADMIN_URL"]
    name = f"api_{secrets.token_hex(4)}"
    password = secrets.token_hex(16)
    admin_url = make_conninfo(server_url, dbname=name)
    with psycopg.connect(server_url, autocommit=True) as owner:
        owner.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            prepared = subprocess.run(
                [sys.executable, "-m", "aiagenthub_db"],
                env={
                    "PATH": os.environ["PATH"],
                    "DATABASE_ADMIN_URL": admin_url,
                    "RUNTIME_DB_PASSWORD": password,
                    "LEDGER_READER_DB_PASSWORD": secrets.token_hex(16),
                    # M3의 역할 둘. 준비 명령이 아직 읽지 않으면 무시된다.
                    "LEDGER_INTAKE_DB_PASSWORD": secrets.token_hex(16),
                    "LEDGER_WRITER_DB_PASSWORD": secrets.token_hex(16),
                },
                capture_output=True,
                text=True,
            )
            assert prepared.returncode == 0, prepared.stdout + prepared.stderr
            yield Database(make_conninfo(admin_url, user="runtime", password=password), admin_url)
        finally:
            owner.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
            # 역할은 DB가 아니라 서버에 속한다. 다른 시험에 남기지 않는다.
            owner.execute(
                "DROP ROLE IF EXISTS runtime, ledger_reader, ledger_intake, ledger_writer"
            )


@pytest.fixture
def server(database: Database, tmp_path: Path) -> Iterator[Server]:
    server = Server(tmp_path, database.url, database.admin_url)
    yield server
    server.process.kill()
    server.process.wait()
    server.client.close()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE app.events SET data = '{}'",
        "UPDATE app.runs SET subject = 'finance-02'",
        "UPDATE app.sessions SET created_by = 'finance-02'",
        "DELETE FROM app.events",
    ],
)
def test_role_cannot_rewrite_the_record(database: Database, statement: LiteralString) -> None:
    """이 파일의 시험이 실제보다 넓은 권한으로 돌지 않는지 확인한다."""
    with psycopg.connect(database.url) as conn:
        # 스키마에 닿지 못해도 같은 오류가 난다. 읽기는 되는 것을 먼저 확인한다.
        conn.execute("SELECT FROM app.events, app.runs, app.sessions")
        with pytest.raises(InsufficientPrivilege):
            conn.execute(statement)


def test_question_follow_up_and_replay(server: Server) -> None:
    session_id = server.ask("예산이 왜 초과됐어?")
    first = server.events(session_id)
    assert types(first) == FULL_RUN
    assert first[0]["data"] == {"text": "예산이 왜 초과됐어?", "user": "finance-01"}
    assert first[2]["data"]["arguments"] == {"department": "영업1팀", "limit": None}
    # jsonb가 받지 않는 NUL은 바뀌고, 줄바꿈으로 오해받는 글자는 이스케이프되어 온전히 온다.
    assert first[3]["data"]["result"] == "a\ufffdb\u2028c"

    response = server.call(
        "POST",
        SESSION + "/messages",
        session_id=session_id,
        user="finance-02",
        json={"message": "영업2팀은?"},
    )
    assert response.status_code == 202
    everything = server.events(session_id)
    assert types(everything) == FULL_RUN * 2
    assert [event["seq"] for event in everything] == list(range(1, 13))
    assert everything[:6] == first
    for after in (0, 5, 11, 12, 99):
        assert server.events(session_id, after) == everything[after:]

    session = server.session(session_id)
    assert (session["agent_id"], session["created_by"]) == ("expense-agent", "finance-01")
    assert session["status"] == "completed"
    one, two = session["runs"]
    assert two["run_id"] == response.json()["run_id"]
    assert [run["message"] for run in (one, two)] == ["예산이 왜 초과됐어?", "영업2팀은?"]
    assert [run["answer"] for run in (one, two)] == ["답: 예산이 왜 초과됐어?", "답: 영업2팀은?"]
    assert [run["subject"] for run in (one, two)] == ["finance-01", "finance-02"]
    assert one["trace_id"] == first[1]["data"]["trace_id"]
    assert one["resumes_run_id"] is None and one["error_code"] is None
    # 접수된 신청이 없는 세션에도 항목은 있다.
    assert session["submitted_requests"] == []


def test_session_lists_the_requests_it_submitted(server: Server) -> None:
    """AC-M3-01. 세션 조회에 접수된 신청의 번호가 접수한 순서로, 번호마다 한 번 실린다."""
    session_id = server.ask("submit:TRQ-000002,TRQ-000001,TRQ-000002")
    first = server.events(session_id)
    response = server.call(
        "POST", SESSION + "/messages", session_id=session_id, json={"message": "submit:TRQ-000003"}
    )
    assert response.status_code == 202
    events = server.events(session_id)
    session = server.session(session_id)
    one, two = session["runs"]
    accepted = [
        event
        for event in events
        if event["type"] == "tool.completed" and event["data"]["tool"] == "request_budget_transfer"
    ]
    assert len(accepted) == 6 and len(first) < len(events)
    # 재개가 같은 단계를 다시 보내면 같은 번호의 tool.completed가 둘이다. 먼저 것을 싣는다.
    assert session["submitted_requests"] == [
        {
            "request_id": request_id,
            "status_at_submission": "pending",
            "tool": "request_budget_transfer",
            "run_id": run["run_id"],
            "call_id": accepted[index]["data"]["call_id"],
        }
        for request_id, run, index in [
            ("TRQ-000002", one, 0),
            ("TRQ-000001", one, 1),
            ("TRQ-000003", two, 4),
        ]
    ]
    # 다른 세션의 신청은 실리지 않는다.
    other = server.ask("submit:TRQ-000009")
    server.events(other)
    assert [r["request_id"] for r in server.session(other)["submitted_requests"]] == ["TRQ-000009"]


def test_denial_is_kept_and_old_events_without_it_are_read(server: Server) -> None:
    """거부의 까닭은 이벤트에 그대로 남는다. 없는 옛 이벤트도 스트림과 조회로 읽힌다."""
    for message, denial in (("deny:over_limit", "over_limit"), ("deny", None)):
        session_id = server.ask(message)
        (refused,) = [
            event["data"]
            for event in server.events(session_id)
            if event["data"].get("error_kind") == "boundary_denied"
        ]
        assert refused.get("denial") == denial
        assert server.session(session_id)["status"] == "completed"


def test_list_shows_my_sessions_by_their_latest_run(server: Server) -> None:
    """가장 최근 실행이 시작된 순서다. 이름은 첫 질문에서 온다. header에는 others가 없다."""
    assert server.call("GET", SESSIONS).json() == {"own": []}
    first = server.ask("  첫\n질문 " + "가" * 100)
    server.events(first)
    second = server.ask("fail:model_unavailable")
    server.events(second)
    other = server.ask("fail:model_error", user="finance-02")
    server.events(other)

    def listed(user: str = "finance-01") -> list[dict[str, Any]]:
        body = server.call("GET", SESSIONS, user=user).json()
        assert list(body) == ["own"]
        return body["own"]

    assert [item["session_id"] for item in listed()] == [second, first]
    assert [item["session_id"] for item in listed("finance-02")] == [other]
    # 후속 질문을 하면 맨 앞으로 온다. 이름은 그대로다.
    server.call("POST", SESSION + "/messages", session_id=first, json={"message": "hold"})
    server.wait_for(first, "tool.started")
    top, below = listed()
    session = server.session(first)
    assert top == {
        "session_id": first,
        "title": "첫 질문 " + "가" * 75,
        "created_by": "finance-01",
        "status": "running",
        "created_at": session["created_at"],
        "last_run_at": session["runs"][-1]["started_at"],
    }
    assert (below["session_id"], below["status"]) == (second, "failed")


def test_stream_follows_a_run_and_reconnects_without_gaps(server: Server) -> None:
    session_id = server.ask("hold")
    server.wait_for(session_id, "tool.started")  # 여기서 연결을 끊어도 실행은 계속된다
    assert server.session(session_id)["status"] == "running"

    with ThreadPoolExecutor() as pool:
        full = pool.submit(server.events, session_id)
        rest = pool.submit(server.events, session_id, 3)
        raw = pool.submit(
            server.client.get,
            f"/v1/sessions/{session_id}/events",
            headers={"X-User-Id": "x", "Last-Event-ID": "3"},
        )
        time.sleep(1.5)
        assert not full.done()
        server.release(session_id)
        assert types(full.result()) == FULL_RUN
        assert rest.result() == full.result()[3:]
        assert raw.result().text.startswith(": keep-alive\n\n")


def test_only_one_of_simultaneous_requests_is_accepted(server: Server) -> None:
    session_id = server.ask("질문")
    server.events(session_id)

    def send(_: int) -> httpx.Response:
        return server.call(
            "POST", SESSION + "/messages", session_id=session_id, json={"message": "hold"}
        )

    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(send, range(8)))
    assert sorted(r.status_code for r in responses) == [202] + [409] * 7
    assert {r.json()["code"] for r in responses if r.status_code == 409} == {"run_in_progress"}
    resume = server.call("POST", SESSION + "/resume", session_id=session_id)
    assert resume.json()["code"] == "run_in_progress"
    server.release(session_id)
    assert types(server.events(session_id)) == FULL_RUN * 2


def test_killed_run_is_interrupted_and_resumed_for_the_original_user(server: Server) -> None:
    session_id = server.ask("hold")
    server.wait_for(session_id, "tool.started")
    server.stop(signal.SIGKILL)
    server.start()

    interrupted = server.session(session_id)
    assert interrupted["status"] == "interrupted"
    before = server.events(session_id)
    assert types(before) == ["message.user", "run.started", "tool.started", "run.interrupted"]

    refused = server.call(
        "POST", SESSION + "/messages", session_id=session_id, json={"message": "다음"}
    )
    assert (refused.status_code, refused.json()["code"]) == (409, "resume_required")

    # 재개한 실행도 끊고, 다른 운영자가 한 번 더 재개한다.
    server.call("POST", SESSION + "/resume", session_id=session_id, user="operator-01")
    with server.client.stream(
        "GET",
        f"/v1/sessions/{session_id}/events",
        headers={"X-User-Id": "x", "Last-Event-ID": "4"},
    ) as response:
        assert any(line == "event: tool.started" for line in response.iter_lines())
    server.stop(signal.SIGKILL)
    server.start()
    server.release(session_id)
    server.call("POST", SESSION + "/resume", session_id=session_id, user="operator-02")

    after = server.events(session_id, len(before))
    assert types(after) == ["run.started", "tool.started", "run.interrupted", *FULL_RUN[1:]]
    session = server.session(session_id)
    assert session["status"] == "completed"
    original = session["runs"][0]["run_id"]
    assert [run["resumes_run_id"] for run in session["runs"]] == [None, original, original]
    assert {run["subject"] for run in session["runs"]} == {"finance-01"}
    assert {run["message"] for run in session["runs"]} == {"hold"}
    assert [run["requested_by"] for run in session["runs"]] == [
        "finance-01",
        "operator-01",
        "operator-02",
    ]

    requests = server.requests(session_id)
    assert {request["message_id"] for request in requests} == {original}
    for request, run in zip(requests, session["runs"], strict=True):
        claims = jwt.decode(
            request["token"], server.key.public_key(), algorithms=["ES256"], audience="mcp-gateway"
        )
        validate(claims, TOKEN)
        assert (claims["sub"], claims["act"]["sub"]) == ("finance-01", "expense-agent")
        assert (claims["sid"], claims["run_id"]) == (session_id, run["run_id"])


def test_termination_signal_records_the_interruption(server: Server) -> None:
    session_id = server.ask("hold")
    server.wait_for(session_id, "tool.started")
    with ThreadPoolExecutor() as pool:  # 스트림이 열려 있어도 정해진 시간 안에 끝난다
        pool.submit(
            server.client.get, f"/v1/sessions/{session_id}/events", headers={"X-User-Id": "x"}
        )
        time.sleep(0.3)
        server.process.send_signal(signal.SIGTERM)
        time.sleep(1)
        # 끝날 때까지 포트를 쥐고 있어, 새 프로세스가 끼어들어 도는 실행을 바꾸지 못한다.
        assert server.process.poll() is None
        with pytest.raises(OSError):
            socket.create_server(("127.0.0.1", server.port))
        assert server.process.wait(timeout=15) == 0
    with psycopg.connect(server.admin_url) as conn:
        row = conn.execute("SELECT status, finished_at IS NOT NULL FROM app.runs").fetchone()
        last = conn.execute("SELECT type FROM app.events ORDER BY seq DESC LIMIT 1").fetchone()
    assert (row, last) == (("interrupted", True), ("run.interrupted",))


def test_second_process_on_the_same_port_leaves_the_running_run_alone(server: Server) -> None:
    session_id = server.ask("hold")
    server.wait_for(session_id, "tool.started")
    second = subprocess.run(
        [sys.executable, Path(__file__).with_name("fake_server.py"), str(server.port)],
        cwd=server.directory,
        env=server.env,
        capture_output=True,
        timeout=20,
    )
    assert second.returncode != 0
    server.release(session_id)
    assert types(server.events(session_id)) == FULL_RUN


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ("fail:model_unavailable", "model_unavailable"),
        ("fail:SECRET-CODE", "internal_error"),
        ("crash", "internal_error"),
    ],
)
def test_failed_run_can_be_resumed(server: Server, message: str, code: str) -> None:
    session_id = server.ask(message)
    events = server.events(session_id)
    assert types(events) == ["message.user", "run.started", "run.failed"]
    assert events[-1]["data"] == {"error_code": code}
    run = server.session(session_id)["runs"][0]
    assert (run["status"], run["error_code"], run["answer"]) == ("failed", code, None)
    assert server.call("POST", SESSION + "/resume", session_id=session_id).status_code == 202


def test_error_codes(server: Server) -> None:
    done = server.ask("질문")
    server.events(done)
    ok = {"message": "질문"}
    json_type = {"Content-Type": "application/json"}

    def code(method: str, path: str, **options: Any) -> tuple[int, str]:
        response = server.call(method, path, **options)
        return response.status_code, response.json()["code"]

    invalid = (400, "invalid_request")
    for body in (
        {},
        {"message": ""},
        {"message": "a" * 8001},
        {"message": "a\0"},
        {"message": 1},
        {"message": "a", "extra": 1},
        {"message": "a", "agent_id": "Bad Agent"},
        {"message": "a", "agent_id": ""},
        {"message": "a", "agent_id": None},
        [],
    ):
        assert code("POST", "/v1/sessions", json=body) == invalid, body
    for content in (b"{", b"", b"\xff", b'{"message": "\\ud800"}', b"[" * 100_000):
        assert code("POST", "/v1/sessions", content=content, headers=json_type) == invalid, content
    assert code("GET", SESSION, session_id="nope") == invalid
    for value in ("-1", "x"):
        headers = {"Last-Event-ID": value}
        assert code("GET", SESSION + "/events", session_id=done, headers=headers) == invalid
    assert server.ask("a" * 8000)

    missing = (401, "missing_identity")
    for user in (None, "Finance 01", "a" * 65, "-a"):
        assert code("POST", "/v1/sessions", user=user, json=ok) == missing
        assert code("POST", "/v1/sessions", user=user, json={}) == missing
        assert code("POST", "/v1/sessions", user=user, content=b"{", headers=json_type) == missing
        assert (
            code("POST", "/v1/sessions", user=user, content=b"\xff", headers=json_type) == missing
        )
        assert code("GET", SESSIONS, user=user) == missing
        for method, path in (("GET", ""), ("GET", "/events"), ("POST", "/resume")):
            assert code(method, SESSION + path, user=user, session_id="nope") == missing
    twice = [("X-User-Id", "finance-01"), ("X-User-Id", "finance-02")]
    assert server.client.get(f"/v1/sessions/{done}", headers=twice).status_code == 401

    for method, path, body in (
        ("GET", "", None),
        ("GET", "/events", None),
        ("POST", "/resume", None),
        ("POST", "/messages", ok),
    ):
        result = code(method, SESSION + path, session_id=uuid4(), json=body)
        assert result == (404, "session_not_found")
    assert code("POST", "/v1/sessions", json={**ok, "agent_id": "nobody"}) == (
        404,
        "agent_not_found",
    )
    assert code("GET", "/docs") == (404, "not_found")
    assert code("DELETE", "/v1/sessions") == (405, "method_not_allowed")
    assert code("POST", SESSION + "/resume", session_id=done) == (409, "nothing_to_resume")
    assert code("POST", "/v1/sessions", json={**ok, "agent_id": "broken-agent"}) == (
        500,
        "internal_error",
    )


def test_secrets_and_messages_stay_out_of_logs_and_errors(server: Server) -> None:
    session_id = server.ask("crash:SECRET-MESSAGE")
    server.events(session_id)
    responses = [
        server.call("POST", "/v1/sessions", json={"message": ["SECRET-MESSAGE"]}),
        server.call("POST", "/v1/sessions", json={"message": "a", "SECRET-FIELD": 1}),
        server.call("POST", "/v1/sessions", json={"message": "a", "agent_id": "broken-agent"}),
    ]
    with psycopg.connect(server.admin_url) as conn:  # DB 오류의 글도 새지 않는다
        conn.execute("ALTER TABLE app.runs ADD CHECK (message <> 'SECRET-MESSAGE')")
    responses.append(server.call("POST", "/v1/sessions", json={"message": "SECRET-MESSAGE"}))
    assert [response.status_code for response in responses] == [400, 400, 500, 500]
    server.stop(signal.SIGTERM)

    log = server.log()
    lines = [json.loads(line) for line in log.splitlines()]  # 모든 줄이 JSON이다
    assert all({"time", "level", "service", "event"} <= line.keys() for line in lines)
    crashed = next(line for line in lines if line["event"] == "run.crashed")
    assert (crashed["session_id"], crashed["error_type"]) == (session_id, "RuntimeError")
    password = conninfo_to_dict(server.env["DATABASE_URL"])["password"]
    token = server.requests(session_id)[0]["token"]
    texts = log + "".join(response.text for response in responses)
    for secret in ("SECRET", str(password), token, server.pem.decode().splitlines()[1]):
        assert secret not in texts


def test_database_failure_does_not_hang_the_stream(server: Server) -> None:
    session_id = server.ask("hold")
    server.wait_for(session_id, "tool.started")
    with psycopg.connect(server.admin_url) as conn:
        conn.execute("ALTER TABLE app.events RENAME TO events_gone")
        conn.commit()
        server.release(session_id)
        deadline = time.monotonic() + 10
        while "run.not_recorded" not in server.log() and time.monotonic() < deadline:
            time.sleep(0.05)
        conn.execute("ALTER TABLE app.events_gone RENAME TO events")
    # 계약의 "알려진 한계": 다시 띄울 때까지 running으로 남는다. 스트림은 닫힌다.
    assert types(server.events(session_id)) == ["message.user", "run.started", "tool.started"]
    assert server.session(session_id)["status"] == "running"
    server.stop(signal.SIGTERM)
    server.start()
    assert server.session(session_id)["status"] == "interrupted"


def test_health_follows_the_database(server: Server) -> None:
    assert server.client.get("/healthz").status_code == 200
    name = conninfo_to_dict(server.env["DATABASE_URL"])["user"]
    with psycopg.connect(os.environ["TEST_DATABASE_ADMIN_URL"], autocommit=True) as conn:
        role = sql.Identifier(str(name))
        conn.execute(sql.SQL("ALTER ROLE {} NOLOGIN").format(role))
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE usename = %s", (name,)
        )
        assert server.client.get("/healthz").status_code == 503
        conn.execute(sql.SQL("ALTER ROLE {} LOGIN").format(role))
    deadline = time.monotonic() + 20
    while server.client.get("/healthz").status_code != 200:
        assert time.monotonic() < deadline


# 로그인 방식(IDENTITY_MODE=oidc). Keycloak 대신 시험이 만든 키로 서명한다.
# 토큰의 확인을 하나하나 보는 것은 test_identity.py에 있다.

ISSUER = "http://127.0.0.1:18080/realms/aiagenthub"
PEOPLE: dict[str, dict[str, list[str]]] = {
    "fin-kim": {"aiagenthub_roles": ["finance_officer"]},
    "lead-choi": {"aiagenthub_roles": ["finance_officer"], "aiagenthub_owns": ["영업1팀"]},
    "lead-park": {"aiagenthub_owns": ["영업2팀"]},
    "staff-jung": {},
    "ops-lee": {"aiagenthub_roles": ["session_operator", "finance_officer"]},
}


class Login:
    """공개 키를 내주는 서버와, 그 키로 서명한 로그인 토큰."""

    def __init__(self) -> None:
        self.key = rsa.generate_private_key(65537, 2048)
        self.issued: list[str] = []
        jwk = RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        body = json.dumps({"keys": [{**jwk, "kid": "s1", "use": "sig"}]}).encode()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self.http = HTTPServer(("127.0.0.1", 0), Handler)
        Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def settings(self) -> dict[str, str]:
        return {
            "IDENTITY_MODE": "oidc",
            "OIDC_ISSUER": ISSUER,
            "OIDC_JWKS_URL": f"http://127.0.0.1:{self.http.server_port}/certs",
        }

    def token(self, user: str, *, seconds: int = 300, **claims: Any) -> str:
        now = int(time.time())
        body = {
            "iss": ISSUER,
            "aud": ["aiagenthub-api", "aiagenthub"],
            "azp": "aiagenthub-chat",
            "typ": "Bearer",
            "preferred_username": user,
            "email": "SECRET-CLAIM",
            "iat": now,
            "exp": now + seconds,
            **PEOPLE[user],
            **claims,
        }
        token = jwt.encode(body, self.key, algorithm="RS256", headers={"kid": "s1"})
        self.issued.append(token)
        return token

    def bearer(self, user: str, **options: Any) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token(user, **options)}"}


@pytest.fixture
def login() -> Iterator[Login]:
    login = Login()
    yield login
    login.http.shutdown()
    login.http.server_close()


@pytest.fixture
def secured(database: Database, tmp_path: Path, login: Login) -> Iterator[Server]:
    """로그인 방식으로 띄운 진입 API. call의 user는 그 사람의 로그인 토큰이 된다."""
    server = Server(tmp_path, database.url, database.admin_url, login.settings)
    server.identify = login.bearer
    yield server
    server.process.kill()
    server.process.wait()
    server.client.close()


def tool_claims(server: Server, session_id: str) -> list[dict[str, Any]]:
    """그 세션의 실행이 받은 도구 토큰의 클레임."""
    found = []
    for request in server.requests(session_id):
        claims = jwt.decode(
            request["token"], server.key.public_key(), algorithms=["ES256"], audience="mcp-gateway"
        )
        validate(claims, TOKEN)
        found.append(claims)
    return found


def test_only_a_login_token_starts_a_session(secured: Server, login: Login) -> None:
    """AC-M3-23. 거부된 요청은 본문이나 세션보다 먼저 401이고 아무것도 남기지 않는다."""
    now = int(time.time())
    good = login.token("fin-kim")
    refused: dict[str, list[tuple[str, str]]] = {
        "토큰 없음": [],
        "이름만 적음": [("X-User-Id", "fin-kim")],
        "만료": [("Authorization", f"Bearer {login.token('fin-kim', iat=now - 60, exp=now - 1)}")],
        "틀린 서명": [("Authorization", f"Bearer {Login().token('fin-kim')}")],
        "다른 발급자": [("Authorization", f"Bearer {login.token('fin-kim', iss='http://x')}")],
        "틀린 대상": [
            ("Authorization", f"Bearer {login.token('fin-kim', aud='aiagenthub-approvals')}")
        ],
        "헤더 둘": [("Authorization", f"Bearer {good}"), ("Authorization", f"Bearer {good}")],
    }
    for name, headers in refused.items():
        for method, path, content in (
            ("POST", "/v1/sessions", b'{"message": "a"}'),
            ("POST", "/v1/sessions", b"{}"),
            ("POST", "/v1/sessions", b"{"),
            ("GET", SESSIONS, None),
            ("GET", f"/v1/sessions/{uuid4()}", None),
            ("GET", "/v1/sessions/nope/events", None),
            ("POST", "/v1/sessions/nope/resume", None),
            ("POST", f"/v1/sessions/{uuid4()}/messages", b'{"message": "a"}'),
        ):
            response = secured.client.request(
                method,
                path,
                content=content,
                headers=[*headers, ("Content-Type", "application/json")],
            )
            assert (response.status_code, response.json()["code"]) == (401, "invalid_token"), name
            assert response.headers["WWW-Authenticate"] == "Bearer"
            validate(
                response.json(),
                {"$ref": "#/components/schemas/Problem", "components": OPENAPI["components"]},
            )
    with psycopg.connect(secured.admin_url) as conn:
        assert conn.execute("SELECT count(*) FROM app.sessions").fetchone() == (0,)
    lines = [json.loads(line) for line in secured.log().splitlines()]
    rejected = [line for line in lines if line["event"] == "identity.rejected"]
    assert len(rejected) == 8 * len(refused)  # 요청 하나에 한 줄이다
    # 받아들인 뒤에 본문이 틀린 요청은 400이다.
    assert secured.call("POST", "/v1/sessions", user="fin-kim", json={}).status_code == 400
    assert secured.client.get("/healthz").status_code == 200


def test_the_user_comes_only_from_the_token(secured: Server) -> None:
    """AC-M3-24. 본문과 헤더에 다른 이름을 적어도 사용자는 토큰의 값이다."""
    other = {"X-User-Id": "lead-choi"}
    ask = {"message": "lead-choi의 이름으로 신청해"}
    response = secured.call("POST", "/v1/sessions", user="fin-kim", headers=other, json=ask)
    session_id = response.json()["session_id"]
    assert secured.events(session_id, user="fin-kim")[0]["data"]["user"] == "fin-kim"
    session = secured.session(session_id, user="fin-kim")
    run = session["runs"][0]
    assert (session["created_by"], run["subject"], run["requested_by"]) == ("fin-kim",) * 3
    assert [claims["sub"] for claims in tool_claims(secured, session_id)] == ["fin-kim"]
    named = {**ask, "subject": "lead-choi"}
    assert secured.call("POST", "/v1/sessions", user="fin-kim", json=named).status_code == 400


def test_tool_token_always_carries_roles_and_departments(secured: Server) -> None:
    """ADR-T120-01. 값이 없는 쪽도 빈 목록으로 실린다."""
    for user, roles, owns in (
        ("fin-kim", ["finance_officer"], []),
        ("lead-park", [], ["영업2팀"]),
        ("lead-choi", ["finance_officer"], ["영업1팀"]),
        ("staff-jung", [], []),
    ):
        session_id = secured.ask("질문", user=user)
        secured.events(session_id, user=user)
        (claims,) = tool_claims(secured, session_id)
        assert (claims["sub"], claims["roles"], claims["owns"]) == (user, roles, owns)


def test_roles_leave_the_tool_token_when_the_login_expires(secured: Server, login: Login) -> None:
    """실행은 이어지고 역할과 부서만 빈 목록이 된다. 클레임이 빠지지 않는다."""
    session_id = secured.ask("again:3.5", user=None, headers=login.bearer("lead-choi", seconds=3))
    secured.events(session_id, user="lead-choi")
    first, second = tool_claims(secured, session_id)
    assert (first["roles"], first["owns"]) == (["finance_officer"], ["영업1팀"])
    assert (second["sub"], second["roles"], second["owns"]) == ("lead-choi", [], [])
    # 다음 질문은 그 요청의 토큰에서 다시 읽는다.
    secured.call(
        "POST",
        SESSION + "/messages",
        user="lead-choi",
        session_id=session_id,
        json={"message": "다음"},
    )
    secured.events(session_id, user="lead-choi")
    assert tool_claims(secured, session_id)[-1]["roles"] == ["finance_officer"]


def test_session_belongs_to_the_one_who_made_it(secured: Server) -> None:
    """AC-M3-27. 남에게는 없는 세션이고, 운영자는 조회와 재개만 된다."""
    session_id = secured.ask("hold", user="lead-choi")
    secured.wait_for(session_id, "tool.started", user="lead-choi")

    def code(method: str, path: str, user: str, **options: Any) -> tuple[int, str | None]:
        if path == "/events":
            # 막혀야 할 스트림이 열리면 끝나지 않는 본문을 기다리게 된다. 상태를 먼저 본다.
            url = f"/v1/sessions/{session_id}/events"
            with secured.client.stream(method, url, headers=secured.identify(user)) as opened:
                if opened.status_code == 200:
                    return 200, None
        response = secured.call(method, SESSION + path, user=user, session_id=session_id, **options)
        return response.status_code, response.json().get("code")

    ask = {"message": "이어서"}
    hidden = (404, "session_not_found")
    owner_only = (403, "not_session_owner")

    def check_strangers() -> None:
        """세션의 상태와 상관없이 같은 답이다."""
        for user in ("fin-kim", "staff-jung"):
            assert code("GET", "", user) == hidden
            assert code("GET", "/events", user) == hidden
            assert code("POST", "/messages", user, json=ask) == hidden
            assert code("POST", "/resume", user) == hidden
        assert code("POST", "/messages", "ops-lee", json=ask) == owner_only
        assert code("GET", "", "ops-lee") == (200, None)

    check_strangers()  # 도는 동안
    secured.stop(signal.SIGKILL)
    secured.start()
    check_strangers()  # 중단된 뒤
    secured.release(session_id)
    assert code("POST", "/resume", "ops-lee") == (202, None)
    assert types(secured.events(session_id, user="ops-lee"))[-1] == "run.completed"
    check_strangers()  # 끝난 뒤
    assert code("POST", "/messages", "lead-choi", json=ask) == (202, None)
    secured.events(session_id, user="lead-choi")

    asked, resumed, followed = secured.session(session_id, user="lead-choi")["runs"]
    assert (resumed["subject"], resumed["requested_by"]) == ("lead-choi", "ops-lee")
    assert followed["requested_by"] == "lead-choi"
    # 운영자가 재개한 실행에는 소유자의 역할도 운영자의 역할도 실리지 않는다(ADR-0017).
    claims = tool_claims(secured, session_id)
    assert [c["run_id"] for c in claims] == [r["run_id"] for r in (asked, resumed, followed)]
    assert {c["sub"] for c in claims} == {"lead-choi"}
    full = (["finance_officer"], ["영업1팀"])
    assert [(c["roles"], c["owns"]) for c in claims] == [full, ([], []), full]


def test_only_an_operator_lists_the_stopped_sessions_of_others(secured: Server) -> None:
    """AC-M4-14. 남의 것은 운영자에게만, 가장 최근 실행이 중단되거나 실패한 것만 나온다."""

    def ids(user: str, key: str = "own", **options: Any) -> list[str]:
        body = secured.call("GET", SESSIONS, user=user, **options).json()
        assert list(body) == (["own", "others"] if user == "ops-lee" else ["own"])
        return [item["session_id"] for item in body[key]]

    def ended(message: str, user: str) -> str:
        session_id = secured.ask(message, user=user)
        secured.events(session_id, user=user)
        return session_id

    interrupted = secured.ask("hold", user="lead-choi")
    secured.wait_for(interrupted, "tool.started", user="lead-choi")
    assert ids("ops-lee", "others") == []  # 도는 동안
    secured.stop(signal.SIGKILL)
    secured.start()
    done = ended("질문", "lead-choi")
    failed = ended("fail:model_error", "fin-kim")
    mine = ended("fail:model_error", "ops-lee")
    running = secured.ask("hold", user="fin-kim")
    secured.wait_for(running, "tool.started", user="fin-kim")

    assert ids("lead-choi") == [done, interrupted]
    assert ids("fin-kim") == [running, failed]
    assert ids("staff-jung") == []
    # 운영자 자신의 실패한 세션은 own에만 있다.
    assert ids("ops-lee") == [mine]
    assert ids("ops-lee", "others") == [failed, interrupted]
    others = secured.call("GET", SESSIONS, user="ops-lee").json()["others"]
    assert [(item["created_by"], item["status"]) for item in others] == [
        ("fin-kim", "failed"),
        ("lead-choi", "interrupted"),
    ]

    # 요청에 적은 이름과 모르는 인자는 읽지 않는다.
    asked = {"user": "lead-choi", "created_by": "lead-choi", "scope": "others", "limit": "1"}
    asked |= {"role": "session_operator", "others": "true"}
    for user, own in (("fin-kim", [running, failed]), ("staff-jung", []), ("ops-lee", [mine])):
        assert ids(user, params=asked, headers={"X-User-Id": "lead-choi"}) == own
    assert ids("ops-lee", "others", params=asked) == [failed, interrupted]

    # 재개해서 끝나면 운영자의 목록에서 빠진다.
    secured.release(interrupted)
    secured.call("POST", SESSION + "/resume", user="ops-lee", session_id=interrupted)
    secured.events(interrupted, user="ops-lee")
    assert ids("ops-lee", "others") == [failed]
    assert ids("ops-lee") == [mine]
    assert ids("lead-choi") == [interrupted, done]


def test_each_list_stops_at_fifty(secured: Server) -> None:
    """남의 것이 많아도 자기 것이 밀리지 않는다. 넘으면 오래된 것이 빠진다."""
    with psycopg.connect(secured.admin_url) as conn:
        for user, count in (("lead-choi", 52), ("ops-lee", 51)):
            conn.execute(
                "WITH s AS (INSERT INTO app.sessions (session_id, agent_id, created_by)"
                "  SELECT gen_random_uuid(), 'expense-agent', %(user)s"
                "  FROM generate_series(1, %(count)s) RETURNING session_id),"
                " n AS (SELECT session_id, row_number() OVER () AS n FROM s)"
                " INSERT INTO app.runs (run_id, session_id, message, subject, requested_by,"
                "  status, started_at, finished_at)"
                " SELECT gen_random_uuid(), session_id, n::text, %(user)s, %(user)s,"
                "  'interrupted', now() - n * interval '1 minute', now() FROM n",
                {"user": user, "count": count},
            )
    body = secured.call("GET", SESSIONS, user="ops-lee").json()
    newest = [str(n) for n in range(1, 51)]
    assert [item["title"] for item in body["own"]] == newest
    assert [item["title"] for item in body["others"]] == newest
    assert {item["created_by"] for item in body["others"]} == {"lead-choi"}


def test_owner_who_resumes_keeps_their_roles(secured: Server) -> None:
    session_id = secured.ask("fail:model_unavailable", user="lead-choi")
    secured.events(session_id, user="lead-choi")
    secured.call("POST", SESSION + "/resume", user="lead-choi", session_id=session_id)
    secured.events(session_id, user="lead-choi")
    claims = tool_claims(secured, session_id)
    assert [c["roles"] for c in claims] == [["finance_officer"]] * 2


def test_login_token_is_kept_nowhere(secured: Server, login: Login) -> None:
    """AC-M3-31. DB, 로그, 하네스가 받는 요청 어디에도 토큰과 읽지 않는 클레임이 없다."""
    session_id = secured.ask("질문", user="lead-choi")
    shown = json.dumps(secured.events(session_id, user="lead-choi"))
    shown += json.dumps(secured.session(session_id, user="lead-choi"))
    crashed = secured.ask("crash", user="lead-choi")
    secured.events(crashed, user="lead-choi")
    broken = {"message": "a", "agent_id": "broken-agent"}
    shown += secured.call("POST", "/v1/sessions", user="lead-choi", json=broken).text
    expired = login.bearer("lead-choi", exp=1)
    shown += secured.client.get(f"/v1/sessions/{session_id}", headers=expired).text
    secured.stop(signal.SIGTERM)

    with psycopg.connect(secured.admin_url) as conn:
        for table in ("sessions", "runs", "events"):
            query = sql.SQL("SELECT t::text FROM app.{} t").format(sql.Identifier(table))
            rows = conn.execute(query).fetchall()
            assert rows
            shown += "".join(row[0] for row in rows)
    given = secured.requests(session_id) + secured.requests(crashed)
    log = secured.log()
    everything = shown + log + json.dumps(given, ensure_ascii=False)
    assert len(login.issued) >= 7
    for token in login.issued:
        for part in token.split(".")[1:]:
            assert part not in everything
    assert "SECRET-CLAIM" not in everything
    # 역할과 부서도 메모리에만 있다. 도구 토큰으로만 나간다.
    for value in ("finance_officer", "영업1팀"):
        assert value not in log
    assert "finance_officer" not in shown
    lines = [json.loads(line) for line in log.splitlines()]
    (rejected,) = [line for line in lines if line["event"] == "identity.rejected"]
    assert rejected.keys() == {"time", "level", "service", "event", "reason"}
    assert (rejected["level"], rejected["reason"]) == ("warning", "expired")


def test_unreachable_keys_are_not_a_wrong_token(
    database: Database, tmp_path: Path, login: Login
) -> None:
    """Keycloak이 없어도 뜬다. 확인하지 못한 요청은 503이고 아무것도 바뀌지 않는다."""
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{closed.getsockname()[1]}/certs"
        server = Server(
            tmp_path, database.url, database.admin_url, {**login.settings, "OIDC_JWKS_URL": url}
        )
        server.identify = login.bearer
        try:
            for body in ({"message": "a"}, {}):
                response = server.call("POST", "/v1/sessions", user="fin-kim", json=body)
                assert response.status_code == 503
                assert response.json()["code"] == "identity_unavailable"
            assert server.call("POST", "/v1/sessions", user=None, json={}).status_code == 401
        finally:
            server.process.kill()
            server.process.wait()
            server.client.close()
    with psycopg.connect(server.admin_url) as conn:
        assert conn.execute("SELECT count(*) FROM app.sessions").fetchone() == (0,)
    events = [json.loads(line) for line in server.log().splitlines()]
    failed = [line for line in events if line["event"] == "identity.unavailable"]
    assert len(failed) == 2
    assert all(line.keys() == {"time", "level", "service", "event"} for line in failed)
