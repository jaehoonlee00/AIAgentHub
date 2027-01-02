"""python -m aiagenthub_approvals를 실제로 띄워 시작, 시작 실패, 로그, 명령을 본다."""

import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from aiagenthub_approvals import cli

from .conftest import closed_port
from .fakes import DATA_VERSION, ISSUER, FakeKeycloak, FakeOpa, FakeWriter
from .test_trail import audit_line, decision_line, write

LEVELS = {"debug", "info", "warning", "error"}
REASON = "이번 분기에는 어렵다"


class Process:
    def __init__(self, directory: Path, env: dict[str, str], port: int) -> None:
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self.output = directory / "stdout.log"
        self.errors = directory / "stderr.log"
        command = [sys.executable, "-m", "aiagenthub_approvals", "--port", str(port)]
        with self.output.open("wb") as out, self.errors.open("wb") as err:
            self.process = subprocess.Popen(command, env=env, stdout=out, stderr=err)

    def lines(self) -> list[dict[str, Any]]:
        """표준 출력의 모든 줄이 계약의 로그여야 한다."""
        lines = [json.loads(line) for line in self.output.read_text("utf-8").split("\n")[:-1]]
        for line in lines:
            assert line["service"] == "approvals" and line["level"] in LEVELS
            assert line["time"].endswith("Z") and isinstance(line["event"], str)
        return lines

    def events(self) -> list[str]:
        return [line["event"] for line in self.lines()]

    def wait_started(self) -> "Process":
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if "service.started" in self.output.read_text("utf-8"):
                return self
            assert self.process.poll() is None, self.output.read_text("utf-8")
            time.sleep(0.05)
        raise AssertionError(self.output.read_text("utf-8"))

    def call(self, method: str, path: str, user: str = "lead-park", **options: Any) -> Any:
        with httpx.Client(base_url=self.url, timeout=20, trust_env=False) as client:
            return client.request(method, path, headers={"X-User-Id": user}, **options)

    def stop(self) -> None:
        self.process.send_signal(signal.SIGTERM)
        assert self.process.wait(timeout=10) == 0
        assert self.errors.read_text("utf-8") == ""


@pytest.fixture
def launch(tmp_path: Path, opa: FakeOpa, writer: FakeWriter) -> Iterator[Callable[..., Process]]:
    started: list[Process] = []
    (tmp_path / "records").mkdir()
    base = {
        "PATH": os.environ["PATH"],
        "POLICY_URL": opa.url,
        "LEDGER_WRITER_URL": writer.url,
        "APPROVAL_LOG_PATH": str(tmp_path / "records" / "approvals.jsonl"),
        "IDENTITY_MODE": "header",
        # 프록시 변수를 따르지 않음을 본다. 따르면 물음이 닫힌 포트로 가서 실패한다.
        "HTTP_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
    }

    def start(port: int | None = None, **changes: str | None) -> Process:
        env = {key: value for key, value in (base | changes).items() if value is not None}
        directory = tmp_path / f"process-{len(started)}"
        directory.mkdir()
        process = Process(directory, env, port or closed_port())
        started.append(process)
        return process

    yield start
    for process in started:
        process.process.kill()
        process.process.wait()


def refused(process: Process) -> list[tuple[str, str | None]]:
    """뜨지 않았다. 1로 끝나고 표준 오류에 아무것도 없다. 오류 줄의 (event, variable)을 돌려준다."""
    assert process.process.wait(timeout=20) == 1
    assert process.errors.read_text("utf-8") == ""
    lines = process.lines()
    assert "service.started" not in [line["event"] for line in lines]
    return [(line["event"], line.get("variable")) for line in lines if line["level"] == "error"]


def records(tmp_path: Path) -> list[dict[str, Any]]:
    text = (tmp_path / "records" / "approvals.jsonl").read_text("ascii")
    return [json.loads(line) for line in text.splitlines()]


def test_starts_decides_and_logs_without_reasons_or_amounts(
    launch: Callable[..., Process], writer: FakeWriter, tmp_path: Path
) -> None:
    process = launch().wait_started()
    first, second = writer.add(), writer.add()
    listed = process.call("GET", "/v1/transfer-requests")
    assert [shown["request_id"] for shown in listed.json()["requests"]] == [
        first["request_id"],
        second["request_id"],
    ]
    assert "server" not in listed.headers
    approved = process.call("POST", f"/v1/transfer-requests/{first['request_id']}/approve")
    assert (approved.status_code, approved.json()["status"]) == (200, "executed")
    rejected = process.call(
        "POST", f"/v1/transfer-requests/{second['request_id']}/reject", json={"reason": REASON}
    )
    assert (rejected.status_code, rejected.json()["status"]) == (200, "rejected")
    denied = process.call(
        "POST", f"/v1/transfer-requests/{first['request_id']}/approve", "staff-jung"
    )
    assert denied.status_code == 403
    process.stop()

    lines = process.lines()
    assert [line["event"] for line in lines] == [
        "service.started",
        "approval.attempt",
        "approval.result",
        "approval.attempt",
        "approval.result",
        "approval.attempt",
        "service.stopped",
    ]
    assert lines[0]["host"] == "127.0.0.1" and lines[0]["port"] == process.port
    attempt = records(tmp_path)[0]
    assert lines[1] | {"time": 0} == {
        "time": 0,
        "level": "info",
        "service": "approvals",
        "event": "approval.attempt",
        "decision_id": attempt["decision_id"],
        "request_id": first["request_id"],
        "action": "approve",
        "user": "lead-park",
        "outcome": "allow",
        "data_version": DATA_VERSION,
    }
    assert (lines[2]["status"], lines[2]["applied"]) == ("executed", True)
    assert (lines[5]["user"], lines[5]["outcome"], lines[5]["reason"]) == (
        "staff-jung",
        "deny",
        "not_budget_owner",
    )
    output = process.output.read_text("utf-8")
    for hidden in (REASON, "500000", "영업2팀", "3900000"):
        assert hidden not in output


@pytest.mark.parametrize(
    "variable", ["POLICY_URL", "LEDGER_WRITER_URL", "APPROVAL_LOG_PATH", "IDENTITY_MODE"]
)
def test_does_not_start_without_a_required_variable(
    launch: Callable[..., Process], variable: str
) -> None:
    assert refused(launch(**{variable: None})) == [("config.invalid", variable)]
    assert refused(launch(**{variable: ""})) == [("config.invalid", variable)]


def test_names_every_missing_variable(launch: Callable[..., Process]) -> None:
    process = launch(POLICY_URL=None, LEDGER_WRITER_URL=None, APPROVAL_LOG_PATH=None)
    assert refused(process) == [
        ("config.invalid", "POLICY_URL"),
        ("config.invalid", "LEDGER_WRITER_URL"),
        ("config.invalid", "APPROVAL_LOG_PATH"),
    ]


@pytest.mark.parametrize("variable", ["POLICY_URL", "LEDGER_WRITER_URL"])
@pytest.mark.parametrize(
    "value",
    [
        "opa:8181",
        "ftp://opa:8181",
        "http://",
        "http://opa:port",
        "http://user:SECRET@opa:8181",
        "http://opa:8181?explain=full",
        "http://opa:8181/?",
        "http://opa:8181#x",
    ],
)
def test_does_not_start_with_an_address_it_should_not_call(
    launch: Callable[..., Process], variable: str, value: str
) -> None:
    process = launch(**{variable: value})
    assert refused(process) == [("config.invalid", variable)]
    assert "SECRET" not in process.output.read_text("utf-8")


@pytest.mark.parametrize("mode", ["Header", "OIDC", " header", "header,oidc", "none"])
def test_does_not_start_with_a_mode_it_does_not_know(
    launch: Callable[..., Process], mode: str
) -> None:
    assert refused(launch(IDENTITY_MODE=mode)) == [("config.invalid", "IDENTITY_MODE")]


def test_login_needs_the_issuer_and_the_address_of_the_keys(launch: Callable[..., Process]) -> None:
    oidc = {
        "IDENTITY_MODE": "oidc",
        "OIDC_ISSUER": ISSUER,
        "OIDC_JWKS_URL": "http://keycloak/certs",
    }
    issuer, keys = ("config.invalid", "OIDC_ISSUER"), ("config.invalid", "OIDC_JWKS_URL")
    cases: list[tuple[dict[str, str | None], list[tuple[str, str | None]]]] = [
        ({"OIDC_ISSUER": None, "OIDC_JWKS_URL": None}, [issuer, keys]),
        ({"OIDC_ISSUER": f"{ISSUER}/"}, [issuer]),
        ({"OIDC_ISSUER": "keycloak/realms/aiagenthub"}, [issuer]),
        ({"OIDC_JWKS_URL": ""}, [keys]),
        ({"OIDC_JWKS_URL": "file:///etc/keys"}, [keys]),
        ({"OIDC_JWKS_URL": "http://user:SECRET@keycloak/certs"}, [keys]),
    ]
    for changes, expected in cases:
        process = launch(**(oidc | changes))
        assert refused(process) == expected, changes
        assert "SECRET" not in process.output.read_text("utf-8")


def test_header_mode_does_not_read_the_login_settings(launch: Callable[..., Process]) -> None:
    launch(OIDC_ISSUER="nonsense", OIDC_JWKS_URL="nonsense").wait_started()


def test_starts_before_keycloak_and_takes_only_login_tokens(
    launch: Callable[..., Process],
    opa: FakeOpa,
    writer: FakeWriter,
    keycloak: FakeKeycloak,
    tmp_path: Path,
) -> None:
    """프록시 변수도 따르지 않는다. 따르면 키를 읽는 요청이 닫힌 포트로 간다."""
    opa.source = "token"
    stored = writer.add()
    oidc = {"IDENTITY_MODE": "oidc", "OIDC_ISSUER": ISSUER}
    down = f"http://127.0.0.1:{closed_port()}/certs"
    early = launch(**oidc, OIDC_JWKS_URL=down).wait_started()
    process = launch(**oidc, OIDC_JWKS_URL=keycloak.certs).wait_started()
    token_file = tmp_path / "desk.token"
    token = keycloak.token()
    token_file.write_text(f"{token}\n", encoding="ascii")

    code, out, err = run_cli(early, "list", token_file=token_file)
    assert (code, out) == (1, "") and "503" in err and "identity_unavailable" in err
    assert early.lines()[-1]["event"] == "identity.unavailable"

    code, out, _ = run_cli(process, "list", token_file=token_file)
    assert code == 0 and stored["request_id"] in out
    code, out, _ = run_cli(process, "approve", stored["request_id"], token_file=token_file)
    assert code == 0 and "실행됨" in out
    assert records(tmp_path)[0]["user"] == "lead-park"
    # 시험용 신원으로는 아무것도 하지 못한다.
    code, out, err = run_cli(process, "list", user="lead-park")
    assert (code, out) == (1, "") and "401" in err and "invalid_token" in err
    process.stop()
    rejected = [line for line in process.lines() if line["event"] == "identity.rejected"]
    assert [(line["level"], line["reason"]) for line in rejected] == [("warning", "missing")]
    assert token.split(".")[2] not in process.output.read_text("utf-8")


def test_does_not_start_when_the_record_cannot_be_written(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    for path in (tmp_path / "no-such-dir" / "approvals.jsonl", tmp_path / "records"):
        errors = refused(launch(APPROVAL_LOG_PATH=str(path)))
        assert errors == [("config.invalid", "APPROVAL_LOG_PATH")]


def test_does_not_follow_a_symlink_at_the_record(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere.jsonl"
    elsewhere.write_text("", encoding="utf-8")
    link = tmp_path / "records" / "approvals.jsonl"
    link.symlink_to(elsewhere)
    assert refused(launch()) == [("config.invalid", "APPROVAL_LOG_PATH")]
    assert elsewhere.read_text(encoding="utf-8") == ""


def test_does_not_start_on_a_taken_port(launch: Callable[..., Process]) -> None:
    with socket.create_server(("127.0.0.1", 0)) as taken:
        process = launch(port=taken.getsockname()[1])
        assert refused(process) == [("startup.failed", None)]
    assert process.lines()[-1]["error_type"] == "OSError"


def test_starts_without_the_policy_and_the_writer(
    launch: Callable[..., Process], writer: FakeWriter, tmp_path: Path
) -> None:
    """OPA나 실행 서비스에 닿지 못하는 것은 시작 실패가 아니다. 그동안의 요청은 503이다."""
    stored = writer.add()
    down = f"http://127.0.0.1:{closed_port()}"
    process = launch(POLICY_URL=down).wait_started()
    answer = process.call("POST", f"/v1/transfer-requests/{stored['request_id']}/approve")
    assert (answer.status_code, answer.json()["code"]) == (503, "policy_unavailable")
    assert process.call("GET", "/v1/transfer-requests").json()["code"] == "policy_unavailable"
    other = launch(LEDGER_WRITER_URL=down).wait_started()
    answer = other.call("POST", f"/v1/transfer-requests/{stored['request_id']}/approve")
    assert (answer.status_code, answer.json()["code"]) == (503, "ledger_unavailable")
    assert writer.decisions == []
    assert [line["event"] for line in process.lines() if line["level"] == "warning"] == [
        "policy.unchecked"
    ] * 2


def test_an_approval_is_finished_and_recorded_after_the_caller_hangs_up(
    launch: Callable[..., Process], writer: FakeWriter, tmp_path: Path
) -> None:
    """부른 쪽이 끊어도 승인 창구는 하던 일을 마친다(contracts/common.md의 시간 제한)."""
    stored = writer.add()
    entered = threading.Event()

    def slow(method: str, path: str, body: Any) -> Any:
        if method != "POST":
            return None
        entered.set()
        time.sleep(1.0)
        return writer.default(method, path, body)

    writer.script = slow
    process = launch().wait_started()
    request = (
        f"POST /v1/transfer-requests/{stored['request_id']}/approve HTTP/1.1\r\n"
        f"Host: 127.0.0.1\r\nX-User-Id: lead-park\r\nContent-Length: 0\r\n\r\n"
    )
    with socket.create_connection(("127.0.0.1", process.port)) as connection:
        connection.sendall(request.encode("ascii"))
        assert entered.wait(timeout=10)
    deadline = time.monotonic() + 10
    while len(records(tmp_path)) < 2 and time.monotonic() < deadline:
        time.sleep(0.05)
    attempt, result = records(tmp_path)
    assert (result["kind"], result["status"], result["applied"]) == ("result", "executed", True)
    assert result["decision_id"] == attempt["decision_id"] == stored["decision_id"]
    process.stop()


def test_a_running_approval_is_finished_before_the_desk_stops(
    launch: Callable[..., Process], writer: FakeWriter, tmp_path: Path
) -> None:
    stored = writer.add()
    entered = threading.Event()

    def slow(method: str, path: str, body: Any) -> Any:
        if method != "POST":
            return None
        entered.set()
        time.sleep(1.0)
        return writer.default(method, path, body)

    writer.script = slow
    process = launch().wait_started()
    answers: list[Any] = []
    path = f"/v1/transfer-requests/{stored['request_id']}/approve"
    caller = threading.Thread(target=lambda: answers.append(process.call("POST", path)))
    caller.start()
    assert entered.wait(timeout=10)
    process.stop()
    caller.join(timeout=10)
    assert [(answer.status_code, answer.json()["status"]) for answer in answers] == [
        (200, "executed")
    ]
    assert [record["kind"] for record in records(tmp_path)] == ["attempt", "result"]


# 명령


def test_the_two_trail_logs_are_optional(
    launch: Callable[..., Process], writer: FakeWriter, tmp_path: Path
) -> None:
    """주지 않아도, 없는 자리를 주어도 뜨고 승인된다. 그 단계만 찾지 못함이다."""
    stored = writer.add()
    path = f"/v1/transfer-requests/{stored['request_id']}"
    none = tmp_path / "none" / "log"
    given = {"TRAIL_AUDIT_LOG_PATH": str(none), "TRAIL_DECISION_LOG_PATH": str(none)}
    empty = dict.fromkeys(given, "")
    for env, unreadable in (({}, 0), (empty, 0), (given, 2)):
        process = launch(**env).wait_started()
        assert process.call("POST", f"{path}/approve").json()["status"] == "executed"
        shown = process.call("GET", f"{path}/trail").json()
        assert [shown[x]["state"] for x in ("judgement", "tool_call")] == ["not_found"] * 2
        assert shown["decision"]["state"] == "found"
        process.stop()
        assert process.events().count("trail.unreadable") == unreadable


def test_the_trail_reads_the_files_it_was_given(
    launch: Callable[..., Process], writer: FakeWriter, tmp_path: Path
) -> None:
    """두 변수가 뒤바뀌지 않는다. 서버를 거친 404의 헤더도 날짜 말고는 같다."""
    stored = writer.add()
    audit, decisions = tmp_path / "audit.log", tmp_path / "decisions.jsonl"
    write(audit, audit_line(stored))
    write(decisions, decision_line(stored))
    process = launch(
        TRAIL_AUDIT_LOG_PATH=str(audit), TRAIL_DECISION_LOG_PATH=str(decisions)
    ).wait_started()
    path = f"/v1/transfer-requests/{stored['request_id']}/trail"
    shown = process.call("GET", path).json()
    assert [shown[x]["state"] for x in ("judgement", "tool_call")] == ["found"] * 2
    answers = [
        process.call("GET", x, user="lead-yoon")
        for x in (path, "/v1/transfer-requests/TRQ-ZZZZZZZZ/trail")
    ]
    assert answers[0].status_code == 404 and answers[0].content == answers[1].content
    hidden, missing = ({**x.headers, "date": ""} for x in answers)
    assert hidden == missing
    process.stop()


def run_cli(
    process: Process, *arguments: str, user: str = "lead-park", token_file: Path | None = None
) -> tuple[int, str, str]:
    command = [sys.executable, "-m", "aiagenthub_approvals.cli", "--url", process.url]
    env = {"PATH": os.environ["PATH"], "HTTP_PROXY": "http://127.0.0.1:9", "PYTHONUTF8": "1"}
    who = ["--user", user] if token_file is None else ["--token-file", str(token_file)]
    done = subprocess.run(
        [*command, *who, *arguments], env=env, capture_output=True, text=True, timeout=40
    )
    return done.returncode, done.stdout, done.stderr


def test_one_command_lists_what_the_owner_may_decide(
    launch: Callable[..., Process], writer: FakeWriter
) -> None:
    """AC-M3-16. 명령 하나로 PRD 4.5절의 항목이 신청마다 나온다."""
    first = writer.add()
    second = writer.add(amount=700000, quarter="2026-Q3", available_at_intake=700000)
    other = writer.add(from_department="영업1팀", expense_item="해외출장비", amount=400000)
    process = launch().wait_started()

    code, out, err = run_cli(process, "list")
    assert (code, err) == (0, "")
    blocks = out.strip().split("\n\n")
    assert len(blocks) == 2
    for block, stored in zip(blocks, (first, second), strict=True):
        for shown in (
            stored["request_id"],
            "승인 대기",
            "fin-kim",
            "expense-agent",
            stored["session_id"],
            f"영업2팀 / 국내출장비 / {stored['quarter']}",
            f"영업3팀 / 국내출장비 / {stored['quarter']}",
            f"{stored['amount']:,}원",
            f"{stored['available_at_intake']:,}원",
            f"finance-budget {stored['contract_version']}",
        ):
            assert shown in block, shown
    assert other["request_id"] not in out

    code, out, err = run_cli(process, "--json", "list", user="lead-choi")
    assert (code, json.loads(out)) == (0, {"requests": [other]})
    code, out, err = run_cli(process, "list", user="lead-yoon")
    assert (code, out) == (0, "신청이 없다.\n")
    code, out, err = run_cli(process, "list", user="staff-jung")
    assert (code, out) == (1, "")
    assert "403" in err and "not_permitted" in err and "not_budget_owner" in err
    assert first["request_id"] not in err


def test_the_command_approves_rejects_and_says_what_happened(
    launch: Callable[..., Process], writer: FakeWriter
) -> None:
    first, second, third = writer.add(), writer.add(), writer.add()
    process = launch().wait_started()
    code, out, _ = run_cli(process, "approve", first["request_id"])
    assert code == 0 and "실행됨" in out and "원장에 반영        됐다" in out
    code, out, _ = run_cli(process, "reject", second["request_id"], "--reason", REASON)
    assert code == 0 and "거절됨" in out and REASON in out and "안 됐다" in out
    code, out, err = run_cli(process, "approve", second["request_id"])
    assert (code, out) == (1, "") and "already_decided" in err
    writer.outcome = "approved"
    code, out, _ = run_cli(process, "approve", third["request_id"])
    assert code == 0 and "승인됐고 실행을 기다린다" in out and "안 됐다" in out
    code, out, _ = run_cli(process, "--json", "show", first["request_id"])
    assert (code, json.loads(out)) == (0, writer.requests[first["request_id"]])
    code, out, err = run_cli(process, "approve", first["request_id"], user="fin-kim")
    assert code == 1 and "not_budget_owner" in err


def test_the_command_spells_out_invisible_characters(
    capsys: pytest.CaptureFixture[str], writer: FakeWriter
) -> None:
    """Cf 글자를 거르기 전에 저장된 사유도 화면을 바꾸지 못한다."""
    stored = writer.add(
        status="rejected", decided_by="lead-park", rejection_reason="승인\u202e됨 \\u000a"
    )
    stored["decided_at"] = "2026-12-30T02:00:00Z"
    print(cli.describe(stored))
    out = capsys.readouterr().out
    assert "승인\\u202e됨 \\u000a" in out and "\u202e" not in out
    assert len(out.strip().splitlines()) == 13


def test_the_command_fails_plainly_when_the_desk_is_down() -> None:
    process = Process.__new__(Process)
    process.url = f"http://127.0.0.1:{closed_port()}"
    code, out, err = run_cli(process, "list")
    assert (code, out) == (1, "") and "받지 못했다" in err


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(["list"], id="신원이 없다"),
        pytest.param(["--user", "a", "--token-file", "{good}", "list"], id="둘 다"),
        pytest.param(["--token", "SECRET.a.b", "list"], id="토큰을 인자에 적었다"),
        pytest.param(["--token=SECRET.a.b", "list"], id="토큰을 등호로 적었다"),
        pytest.param(["--user", "a", "--token", "SECRET", "list"], id="신원 뒤의 토큰"),
        pytest.param(["--user", "a", "list", "--token", "SECRET"], id="명령 뒤의 토큰"),
        pytest.param(["--user", "a", "list", "--status", "SECRET"], id="없는 상태"),
        pytest.param(["--user", "a", "--json=SECRET", "list"], id="값을 받지 않는 인자"),
        pytest.param(["--token-file", "{none}", "list"], id="없는 파일"),
        pytest.param(["--token-file", "{folder}", "list"], id="디렉터리"),
        pytest.param(["--token-file", "{empty}", "list"], id="빈 파일"),
        pytest.param(["--token-file", "{other}", "list"], id="토큰이 아닌 파일"),
        pytest.param(["--token-file", "{korean}", "list"], id="ASCII가 아닌 파일"),
        pytest.param(["--user", "lead-park", "show", "../transfer-requests"], id="경로인 번호"),
        pytest.param(
            ["--user", "lead-park", "approve", "TRQ-00000001/approve?x="], id="덧붙인 번호"
        ),
        pytest.param(["--user", "lead-park", "approve", "TRQ-00000001\n"], id="줄바꿈이 붙은 번호"),
    ],
)
def test_the_command_sends_nothing_it_should_not(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
) -> None:
    """요청을 만들기 전에 2로 끝난다. 파일의 내용은 출력에 없다."""
    paths = {name: tmp_path / name for name in ("good", "none", "folder", "empty", "other")}
    paths["korean"] = tmp_path / "korean"
    paths["good"].write_text("a.b.c", encoding="ascii")
    paths["folder"].mkdir()
    paths["empty"].write_text("\n", encoding="ascii")
    paths["other"].write_text("SECRET=hidden\nX-User-Id: lead-park\n", encoding="ascii")
    paths["korean"].write_text("SECRET 영업2팀", encoding="utf-8")

    def called(*_: Any, **__: Any) -> None:
        raise AssertionError("요청을 만들었다")

    monkeypatch.setattr(cli.httpx2, "Client", called)
    given = [argument.format(**paths) if argument[0] == "{" else argument for argument in arguments]
    with pytest.raises(SystemExit) as ended:
        cli.main(given)
    assert ended.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err
    assert "SECRET" not in captured.err and "hidden" not in captured.err


def test_json_output_spells_out_every_invisible_character(
    launch: Callable[..., Process], writer: FakeWriter
) -> None:
    stored = writer.add(
        status="rejected",
        decided_by="lead-park",
        decided_at="2026-12-30T02:00:00Z",
        rejection_reason="승인\u202e됨",
    )
    process = launch().wait_started()
    code, out, _ = run_cli(process, "--json", "show", stored["request_id"])
    assert code == 0 and out.isascii() and "\\u202e" in out
    assert json.loads(out) == stored
