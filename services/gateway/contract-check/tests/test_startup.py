"""python -m aiagenthub_contract_check를 실제로 띄워 시작, 시작 실패, 로그를 본다."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import grpc
import pytest
from aiagenthub_context import load_packages
from aiagenthub_contract_check import ext_mcp_pb2_grpc

from .conftest import (
    CONTROLS_FILE,
    GATEWAY_CONFIG,
    PACKAGE_ID,
    TRANSFER,
    FakeLedger,
    FakeOpa,
    check_request,
    deny,
    new_controlled_identity,
    transfer,
    write_package,
)

LEVELS = {"debug", "info", "warning", "error"}

MARKER = "예외의-글-41c7"
# 시험 안의 가짜. 띄우는 프로세스에서만 라이브러리가 {PACKAGE_ID}를 읽다 예외를 내게 한다.
EXPLODING_LIBRARY = f"""
from aiagenthub_context import loader

_checked = loader.validate_document


def _explode(doc, **kwargs):
    if kwargs["directory_name"] == "{PACKAGE_ID}":
        raise LookupError("{MARKER} " + repr(doc))
    return _checked(doc, **kwargs)


loader.validate_document = _explode
"""


class Process:
    def __init__(self, tmp_path: Path, env: dict[str, str], port: int) -> None:
        self.port = port
        self.output = tmp_path / "stdout.log"
        self.errors = tmp_path / "stderr.log"
        command = [sys.executable, "-m", "aiagenthub_contract_check", "--port", str(port)]
        with self.output.open("wb") as out, self.errors.open("wb") as err:
            self.process = subprocess.Popen(command, env=env, stdout=out, stderr=err)

    def lines(self) -> list[dict[str, Any]]:
        """표준 출력의 모든 줄이 계약의 로그여야 한다."""
        lines = [json.loads(line) for line in self.output.read_text("utf-8").split("\n")[:-1]]
        for line in lines:
            assert line["service"] == "contract-check" and line["level"] in LEVELS
            assert line["time"].endswith("Z") and isinstance(line["event"], str)
        return lines

    def events(self) -> list[str]:
        return [line["event"] for line in self.lines()]

    def wait_started(self) -> None:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if "service.started" in self.output.read_text("utf-8"):
                return
            assert self.process.poll() is None, self.output.read_text("utf-8")
            time.sleep(0.05)
        raise AssertionError(self.output.read_text("utf-8"))

    def ask(self, arguments: Any = None, **options: Any) -> str | None:
        with grpc.insecure_channel(f"127.0.0.1:{self.port}") as channel:
            stub = ext_mcp_pb2_grpc.ExtMcpStub(channel)
            # 게이트웨이가 넘기는 것처럼 접수 키까지 싣는다.
            options.setdefault("identity", new_controlled_identity())
            result = stub.CheckRequest(check_request(arguments, **options), timeout=15)
        return result.error.reason if result.WhichOneof("result") == "error" else None


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture
def launch(tmp_path: Path, ledger: FakeLedger, opa: FakeOpa) -> Iterator[Callable[..., Process]]:
    """환경을 바꿔 가며 띄운다. 기본은 저장소의 패키지, 저장소의 통제 선언, 시험용 설정이다."""
    started: list[Process] = []
    packages = write_package(tmp_path / "packages")
    config = tmp_path / "config.yaml"
    config.write_text(GATEWAY_CONFIG, encoding="utf-8")
    (tmp_path / "decisions").mkdir()
    base = {
        "PATH": os.environ["PATH"],
        "CONTEXT_PACKAGES_DIR": str(packages),
        "CONTRACT_CHECK_GATEWAY_CONFIG": str(config),
        "CONTRACT_LOOKUP_URL": ledger.url,
        "CONTRACT_DECISION_LOG_PATH": str(tmp_path / "decisions" / "decisions.jsonl"),
        "POLICY_URL": opa.url,
        "CONTROLS_FILE": str(CONTROLS_FILE),
        # 프록시 변수를 따르지 않음을 본다. 따르면 조회와 정책의 물음이 닫힌 포트로 가서 실패한다.
        "HTTP_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
    }

    def start(**changes: str | None) -> Process:
        env = {key: value for key, value in (base | changes).items() if value is not None}
        process = Process(tmp_path, env, free_port())
        started.append(process)
        return process

    yield start
    for process in started:
        process.process.kill()
        process.process.wait()


def process_text(lines: list[dict[str, Any]]) -> str:
    return json.dumps(lines, ensure_ascii=False)


def refused(process: Process) -> list[dict[str, Any]]:
    """뜨지 않았다. 0이 아닌 코드로 끝나고 표준 오류에 아무것도 없다."""
    assert process.process.wait(timeout=20) == 1
    assert process.errors.read_text("utf-8") == ""
    lines = process.lines()
    assert "service.started" not in [line["event"] for line in lines]
    return [line for line in lines if line["level"] == "error"]


@contextmanager
def stopped(process: Process) -> Generator[None]:
    yield
    process.process.send_signal(signal.SIGTERM)
    assert process.process.wait(timeout=10) == 0


def test_starts_answers_and_logs_without_inputs_or_balances(
    launch: Callable[..., Process], ledger: FakeLedger, opa: FakeOpa, tmp_path: Path
) -> None:
    packages = load_packages(tmp_path / "packages")
    ledger.reset(packages[PACKAGE_ID])
    process = launch()
    process.wait_started()
    with stopped(process):
        passed = new_controlled_identity()
        assert process.ask(transfer(), identity=passed) is None
        reason = process.ask(transfer(amount=3_900_001))
        assert reason is not None and reason.startswith("contract_violation contract.")
        other = new_controlled_identity() | {"agent": "expense-agent"}
        assert process.ask(transfer(), identity=other) == "control_denied not_allowed"
        with pytest.raises(grpc.RpcError):
            process.ask(raw='{"name":"영업2팀","name":"x"}'.encode())
        opa.result = deny("over_limit")
        assert process.ask(transfer()) == "policy_denied over_limit"
        opa.result = {}
        assert process.ask(transfer()) == "policy_unchecked policy_invalid"
    lines = process.lines()
    events = [line["event"] for line in lines]
    assert events == [
        "context.loaded",
        "contract.loaded",
        "service.started",
        "contract.checked",
        "contract.checked",
        "control.denied",
        "check.failed",
        "contract.checked",
        "policy.unchecked",
        "contract.checked",
        "service.stopped",
    ]
    version = packages[PACKAGE_ID].version
    assert lines[0] | {"time": ""} == {
        "time": "",
        "level": "info",
        "service": "contract-check",
        "event": "context.loaded",
        "package": PACKAGE_ID,
        "version": version,
    }
    assert lines[1]["tools"] == [TRANSFER] and lines[1]["controlled"] == [TRANSFER]
    assert lines[2]["host"] == "127.0.0.1" and lines[2]["port"] == process.port
    assert lines[3] | {"time": ""} == {
        "time": "",
        "level": "info",
        "service": "contract-check",
        "event": "contract.checked",
        "call_id": passed["call_id"],
        "tool": TRANSFER,
        "outcome": "pass",
        "session_id": passed["session_id"],
        "run_id": passed["run_id"],
    }
    assert lines[4]["outcome"] == "violation"
    assert lines[5] | {"time": ""} == {
        "time": "",
        "level": "warning",
        "service": "contract-check",
        "event": "control.denied",
        "tool": TRANSFER,
        "call_id": other["call_id"],
        "reason": "not_allowed",
    }
    assert lines[7]["outcome"] == "denied"
    assert lines[8]["level"] == "warning" and lines[8]["reason"] == "policy_invalid"
    assert lines[9]["outcome"] == "unchecked"
    assert lines[6]["level"] == "error" and lines[6]["error_type"] == "DuplicateKeyError"
    assert lines[6]["error_at"].startswith("aiagenthub_contract_check/service.py:")
    # 로그와 판정 기록에 도구의 입력, 잔액, 조회한 주소, 예외의 글이 없다.
    written = process.output.read_text("utf-8") + process.errors.read_text("utf-8")
    # 판정 기록에는 M3부터 통과와 위반의 근거로 읽은 값(observed) 하나가 남는다. 그 밖에는 없다.
    decisions = (tmp_path / "decisions" / "decisions.jsonl").read_text("utf-8")
    assert decisions.count("3900000") == 2 and decisions.count('"observed":3900000') == 2
    written += decisions.replace('"observed":3900000', "")
    for secret in ("영업", "출장비", "1000000", "3900000", "3900001", "6000000", "2100000"):
        assert secret not in written
    assert ledger.url not in written and opa.url not in written and "Traceback" not in written
    assert len(ledger.received) == 2
    # 정책에는 네 번 물었다. 허용되지 않은 에이전트와 읽을 수 없는 물음으로는 묻지 않았다.
    assert len(opa.received) == 4


@pytest.mark.parametrize(
    "variable",
    [
        "CONTRACT_CHECK_GATEWAY_CONFIG",
        "CONTRACT_LOOKUP_URL",
        "CONTRACT_DECISION_LOG_PATH",
        "POLICY_URL",
        "CONTROLS_FILE",
    ],
)
def test_does_not_start_without_a_required_variable(
    launch: Callable[..., Process], variable: str
) -> None:
    errors = refused(launch(**{variable: None}))
    assert [(line["event"], line["variable"]) for line in errors] == [("config.invalid", variable)]


def test_names_every_missing_variable(launch: Callable[..., Process]) -> None:
    errors = refused(
        launch(
            CONTRACT_CHECK_GATEWAY_CONFIG=None,
            CONTRACT_LOOKUP_URL="ftp://secret-host/mcp",
            CONTRACT_DECISION_LOG_PATH="",
            POLICY_URL="http://secret-host:8181?explain=full",
            CONTROLS_FILE="",
        )
    )
    assert [line["variable"] for line in errors] == [
        "CONTRACT_CHECK_GATEWAY_CONFIG",
        "CONTRACT_LOOKUP_URL",
        "CONTRACT_DECISION_LOG_PATH",
        "POLICY_URL",
        "CONTROLS_FILE",
    ]
    assert "secret-host" not in process_text(errors)


def test_does_not_start_without_packages(launch: Callable[..., Process], tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    for directory in (tmp_path / "none", empty):
        errors = refused(launch(CONTEXT_PACKAGES_DIR=str(directory)))
        assert [(line["event"], line["variable"]) for line in errors] == [
            ("config.invalid", "CONTEXT_PACKAGES_DIR")
        ]


def test_does_not_start_with_a_wrong_package(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    def break_contract(text: str) -> str:
        # 계약이 없는 지표를 가리킨다(규칙 7의 나).
        return text.replace("        metric: available_balance\n", "        metric: no_such\n")

    cases = {
        "broken": write_package(tmp_path / "broken", break_contract),
        "unparsable": write_package(tmp_path / "unparsable", lambda text: text + "\n: [\n"),
        "secret": write_package(tmp_path / "secret", lambda text: text.replace("잔액", "SECRET")),
    }
    # 맞는 패키지 옆에 틀린 것이 하나만 있어도 뜨지 않는다.
    (cases["secret"] / "stray").mkdir()
    for name, directory in cases.items():
        process = launch(CONTEXT_PACKAGES_DIR=str(directory))
        errors = refused(process)
        assert errors and {line["event"] for line in errors} == {"context.invalid"}, name
        assert all(isinstance(line["problems"], int) and line["problems"] > 0 for line in errors)
        # 틀린 곳의 내용은 로그에 넣지 않는다.
        assert "SECRET" not in process.output.read_text("utf-8")
    assert [line["package"] for line in refused(launch(CONTEXT_PACKAGES_DIR=str(cases["secret"])))]


def test_unexpected_error_while_reading_leaves_only_its_kind(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    """읽다 난 예상 밖의 예외는 그 패키지의 context.invalid에 error_type으로만 남는다(T-061)."""
    directory = write_package(tmp_path / "exploding")
    # 형식만 틀린 패키지를 옆에 둔다. 그 줄에는 error_type이 없다.
    (directory / "other").mkdir()
    (directory / "other" / "package.yaml").write_text("id: other\nSECRET: [", "utf-8")
    patch = tmp_path / "patch"
    patch.mkdir()
    (patch / "sitecustomize.py").write_text(EXPLODING_LIBRARY, "utf-8")
    process = launch(CONTEXT_PACKAGES_DIR=str(directory), PYTHONPATH=str(patch))
    unexpected, wrong = refused(process)
    assert unexpected | {"time": ""} == {
        "time": "",
        "level": "error",
        "service": "contract-check",
        "event": "context.invalid",
        "package": PACKAGE_ID,
        "problems": 1,
        "error_type": "LookupError",
    }
    assert unexpected["error_type"].isidentifier()
    assert wrong | {"time": ""} == {
        "time": "",
        "level": "error",
        "service": "contract-check",
        "event": "context.invalid",
        "package": "other",
        "problems": 1,
    }
    # 예외의 글, 경로, 패키지의 내용은 로그에 없다.
    written = process.output.read_text("utf-8")
    for hidden in (MARKER, str(tmp_path), "SECRET", "잔액", "schema_version", "Traceback"):
        assert hidden not in written


@pytest.mark.parametrize(
    "text",
    [
        None,  # 파일이 없다
        "mcp: [",
        GATEWAY_CONFIG.replace("allow:", "deny:"),
        GATEWAY_CONFIG + "# $HOME\n",
        GATEWAY_CONFIG.replace('"expense-tester"', '"SECRET-agent"'),
        "mcp:\n  policies:\n    mcpAuthorization:\n      rules:\n      - require: 'true'\n",
    ],
)
def test_does_not_start_with_a_config_it_cannot_follow(
    launch: Callable[..., Process], tmp_path: Path, text: str | None
) -> None:
    path = tmp_path / "other.yaml"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    process = launch(CONTRACT_CHECK_GATEWAY_CONFIG=str(path))
    errors = refused(process)
    assert [(line["event"], line["variable"]) for line in errors] == [
        ("config.invalid", "CONTRACT_CHECK_GATEWAY_CONFIG")
    ]
    assert "SECRET" not in process.output.read_text("utf-8")


def test_does_not_start_when_the_decision_log_cannot_be_written(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    for path in (tmp_path / "no-such-dir" / "decisions.jsonl", tmp_path / "decisions"):
        errors = refused(launch(CONTRACT_DECISION_LOG_PATH=str(path)))
        assert [(line["event"], line["variable"]) for line in errors] == [
            ("config.invalid", "CONTRACT_DECISION_LOG_PATH")
        ]


def test_does_not_start_on_a_taken_port(launch: Callable[..., Process], tmp_path: Path) -> None:
    first = launch()
    first.wait_started()
    env = dict(os.environ) | {
        "CONTEXT_PACKAGES_DIR": str(tmp_path / "packages"),
        "CONTRACT_CHECK_GATEWAY_CONFIG": str(tmp_path / "config.yaml"),
        "CONTRACT_LOOKUP_URL": "http://127.0.0.1:9/mcp",
        "CONTRACT_DECISION_LOG_PATH": str(tmp_path / "decisions" / "decisions.jsonl"),
        "POLICY_URL": "http://127.0.0.1:9",
        "CONTROLS_FILE": str(CONTROLS_FILE),
    }
    second = Process(tmp_path / "decisions", env, first.port)
    try:
        assert second.process.wait(timeout=20) == 1
        assert second.lines()[-1]["event"] == "startup.failed"
        assert "service.started" not in second.events()
    finally:
        second.process.kill()


def drop_contracts(text: str) -> str:
    return text[: text.index("\ncontracts:\n")] + "\n"


def controls_error(process: Process) -> None:
    errors = refused(process)
    assert [(line["event"], line["variable"]) for line in errors] == [
        ("config.invalid", "CONTROLS_FILE")
    ]


def test_does_not_start_when_a_declared_tool_has_no_contract(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    """M2에서는 계약을 지운 패키지로도 떠서 모든 호출을 통과시켰다. 선언이 그것을 닫는다."""
    directory = write_package(tmp_path / "bare", drop_contracts)
    controls_error(launch(CONTEXT_PACKAGES_DIR=str(directory)))


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("tools: {}\n", id="빈 선언"),
        pytest.param(
            "tools:\n  another_tool:\n    policy: request\n    contract: required\n"
            "    intake_key: required\n",
            id="낡은 선언",
        ),
    ],
)
def test_does_not_start_when_a_tool_with_a_contract_is_not_declared(
    launch: Callable[..., Process], tmp_path: Path, text: str
) -> None:
    """선언이 비거나 낡은 채 붙으면 전용 신청이 정책 없이 지나간다. 그래서 뜨지 않는다."""
    controls = tmp_path / "controls.yaml"
    controls.write_text(text, encoding="utf-8")
    controls_error(launch(CONTROLS_FILE=str(controls)))


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="없는 파일"),
        pytest.param("tools: [", id="YAML이 아니다"),
        pytest.param("도구-이름-9f3a: {}\n", id="형식이 틀리다"),
        pytest.param(
            f"tools:\n  {TRANSFER}:\n    policy: request\n    contract: optional\n"
            "    intake_key: required\n",
            id="계약을 끈 선언",
        ),
        pytest.param(
            f"tools:\n  {TRANSFER}:\n    policy: request\n    contract: required\n",
            id="접수 키가 빠진 선언",
        ),
    ],
)
def test_does_not_start_with_a_declaration_it_cannot_follow(
    launch: Callable[..., Process], tmp_path: Path, text: str | None
) -> None:
    controls = tmp_path / "controls.yaml"
    if text is not None:
        controls.write_text(text, encoding="utf-8")
    process = launch(CONTROLS_FILE=str(controls))
    controls_error(process)
    # 파일에서 온 글을 로그에 옮기지 않는다.
    assert "9f3a" not in process.output.read_text("utf-8")


def test_starts_with_neither_contracts_nor_declared_tools(
    launch: Callable[..., Process], tmp_path: Path, opa: FakeOpa
) -> None:
    """계약도 선언도 없으면 뜬다. 모든 호출이 통과이고 정책에 묻지 않는다."""
    directory = write_package(tmp_path / "bare", drop_contracts)
    controls = tmp_path / "controls.yaml"
    controls.write_text("tools: {}\n", encoding="utf-8")
    process = launch(CONTEXT_PACKAGES_DIR=str(directory), CONTROLS_FILE=str(controls))
    process.wait_started()
    with stopped(process):
        assert process.ask(transfer(amount=3_900_001)) is None
    # 무엇이 걸려 있는지는 이 줄로 안다.
    loaded = [line for line in process.lines() if line["event"] == "contract.loaded"]
    assert [(line["tools"], line["controlled"]) for line in loaded] == [([], [])]
    assert opa.received == []


def test_starts_without_the_policy_engine_and_denies_only_the_declared_tool(
    launch: Callable[..., Process],
) -> None:
    """시작할 때 OPA에 닿는지는 보지 않는다. 닿지 못하는 동안 선언된 도구의 호출만 거부된다."""
    process = launch(POLICY_URL="http://127.0.0.1:9")
    process.wait_started()
    with stopped(process):
        assert process.ask(transfer()) == "policy_unchecked policy_unavailable"
        assert process.ask({}, tool="get_budget_status") is None


def test_starts_without_the_ledger(launch: Callable[..., Process]) -> None:
    process = launch(CONTRACT_LOOKUP_URL="http://127.0.0.1:9/mcp")
    process.wait_started()
    with stopped(process):
        reason = process.ask(transfer())
        assert reason is not None and reason.startswith(
            "contract_unchecked lookup_failed contract."
        )


def test_does_not_follow_a_symlink_at_the_decision_log(
    launch: Callable[..., Process], tmp_path: Path
) -> None:
    """판정 기록의 자리에 심볼릭 링크가 있으면 따라가 다른 파일에 쓰지 않고 뜨지 않는다."""
    elsewhere = tmp_path / "elsewhere.jsonl"
    elsewhere.write_text("", encoding="utf-8")
    link = tmp_path / "decisions" / "decisions.jsonl"
    link.symlink_to(elsewhere)
    errors = refused(launch(CONTRACT_DECISION_LOG_PATH=str(link)))
    assert [(line["event"], line["variable"]) for line in errors] == [
        ("config.invalid", "CONTRACT_DECISION_LOG_PATH")
    ]
    assert elsewhere.read_text(encoding="utf-8") == ""


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda text: text.replace("expense-tester", "expense-other"), id="규칙"),
        pytest.param(lambda text: text + "# 주석\n", id="주석 한 줄"),
        pytest.param(None, id="지움"),
    ],
)
def test_no_answer_once_the_gateway_config_changes(
    launch: Callable[..., Process], tmp_path: Path, change: Callable[[str], str] | None
) -> None:
    """게이트웨이는 설정 파일이 바뀌면 다시 띄우지 않아도 새 규칙을 쓴다.

    여기의 규칙은 시작할 때 읽은 것이라, 파일이 달라지면 어떤 도구 호출에도 답하지 않는다.
    답했다면 새로 허용된 에이전트의 호출이 계약의 검사 없이 실행된다.
    """
    config = tmp_path / "config.yaml"
    original = config.read_text(encoding="utf-8")
    process = launch()
    process.wait_started()
    with stopped(process):
        assert process.ask(tool="list_expenses") is None
        if change is None:
            config.unlink()
        else:
            config.write_text(change(original), encoding="utf-8")
        for name in ("list_expenses", "request_budget_transfer"):
            with pytest.raises(grpc.RpcError) as caught:
                process.ask(tool=name)
            error = caught.value
            assert isinstance(error, grpc.Call)
            assert error.code() == grpc.StatusCode.FAILED_PRECONDITION
            assert error.details() == "contract check failed"
        # 같은 내용으로 돌아오면 게이트웨이의 규칙도 돌아온 것이라 다시 답한다.
        config.write_text(original, encoding="utf-8")
        assert process.ask(tool="list_expenses") is None
    events = process.events()
    assert events.count("config.changed") == 2
    assert not (tmp_path / "decisions" / "decisions.jsonl").read_text(encoding="utf-8")


def test_refuses_questions_over_the_size_limit(launch: Callable[..., Process]) -> None:
    """받는 물음은 256KB까지다. 넘으면 gRPC 오류라서 게이트웨이가 그 호출을 막는다."""
    process = launch()
    process.wait_started()

    def params(size: int) -> bytes:
        return json.dumps({"name": "list_expenses", "arguments": {"note": "가" * size}}).encode()

    with stopped(process):
        # 계약이 없는 도구라 한도 안이면 통과다. json.dumps는 한글 한 자를 6바이트로 적는다.
        assert process.ask(raw=params(200 * 1024 // 6)) is None
        with pytest.raises(grpc.RpcError) as caught:
            process.ask(raw=params(300 * 1024 // 6))
        error = caught.value
        assert isinstance(error, grpc.Call)
        assert error.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
