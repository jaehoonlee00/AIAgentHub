"""entrypoint.sh의 약속(contracts/gateway/README.md)을 가짜 실행 파일로 확인한다."""

import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

ENTRYPOINT = Path(__file__).resolve().parents[1] / "entrypoint.sh"


class Runner:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.audit = directory / "audit.log"
        self.env = {
            "PATH": os.environ["PATH"],
            "SESSION_KEY": "00",
            "AUDIT_LOG_PATH": str(self.audit),
            "AGENTGATEWAY_BIN": str(directory / "fake"),
        }

    def fake(self, body: str, name: str = "fake") -> None:
        path = self.directory / name
        path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
        path.chmod(0o755)

    def start(self) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [ENTRYPOINT],
            cwd=self.directory,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

    def run(self) -> tuple[int, str, str]:
        process = self.start()
        out, err = process.communicate(timeout=10)
        return process.returncode, out, err


@pytest.fixture
def runner(tmp_path: Path) -> Runner:
    runner = Runner(tmp_path)
    runner.fake('echo "started $*"; echo "problem" >&2; exit 7')
    return runner


def test_output_is_appended_and_exit_code_is_kept(runner: Runner) -> None:
    runner.audit.write_text("before\n", encoding="utf-8")
    code, out, err = runner.run()
    assert (code, out, err) == (7, "started -f config.yaml\n", "problem\n")
    assert runner.audit.read_text(encoding="utf-8") == "before\nstarted -f config.yaml\n"
    assert sorted(path.name for path in runner.directory.iterdir()) == ["audit.log", "fake"]


def test_missing_binary_fails(runner: Runner) -> None:
    # 물려받은 변수가 종료 코드에 섞이지 않는지도 본다.
    runner.env |= {"AGENTGATEWAY_BIN": "/nonexistent", "code": "0"}
    assert runner.run()[0] == 127


def test_script_is_executable() -> None:
    assert os.access(ENTRYPOINT, os.X_OK)


@pytest.mark.parametrize("name", ["SESSION_KEY", "AUDIT_LOG_PATH"])
@pytest.mark.parametrize("value", [None, ""])
def test_required_variables(runner: Runner, name: str, value: str | None) -> None:
    del runner.env[name]
    if value is not None:
        runner.env[name] = value
    code, out, err = runner.run()
    assert (code, out) == (1, "")
    assert name in err


@pytest.mark.parametrize("target", ["missing/audit.log", "."])
def test_unwritable_audit_file_stops_the_start(runner: Runner, target: str) -> None:
    # 시험을 root로 돌려도 실패하는 경로를 쓴다.
    runner.env["AUDIT_LOG_PATH"] = str(runner.directory / target)
    code, out, err = runner.run()
    assert (code, out) == (1, "")
    assert "이어 쓸 수 없다" in err


def test_early_signal_leaves_nothing_behind(runner: Runner) -> None:
    runner.fake("exec sleep 30")
    for step in range(30):
        process = runner.start()
        time.sleep(step / 1000)
        process.terminate()
        process.communicate(timeout=10)
        assert process.returncode in (-signal.SIGTERM, 128 + signal.SIGTERM)
        assert not list(runner.directory.glob("*.pipe.*"))


def test_binary_defaults_to_path(runner: Runner) -> None:
    del runner.env["AGENTGATEWAY_BIN"]
    runner.env["PATH"] = f"{runner.directory}:{runner.env['PATH']}"
    runner.fake("echo from-path", "agentgateway")
    assert runner.run()[:2] == (0, "from-path\n")


@pytest.mark.parametrize(("given", "expected"), [(None, "false"), ("", "false"), ("true", "true")])
def test_ipv6_default(runner: Runner, given: str | None, expected: str) -> None:
    if given is not None:
        runner.env["IPV6_ENABLED"] = given
    runner.fake('echo "$IPV6_ENABLED"')
    assert runner.run()[1] == f"{expected}\n"


def test_overriding_variables_do_not_reach_the_gateway(runner: Runner) -> None:
    for name in ("ADMIN_ADDR", "RUST_LOG", "LOCAL_XDS_PATH", "XDS_ADDRESS", "ANYTHING_ELSE"):
        runner.env[name] = "off"
    runner.env["SESSION_KEY"] = "0a $HOME `id`"
    runner.fake("env")
    passed = dict(line.split("=", 1) for line in runner.run()[1].splitlines())
    # 가짜 실행 파일의 셸이 스스로 더하는 것은 뺀다.
    for name in ("PWD", "OLDPWD", "SHLVL", "_"):
        passed.pop(name, None)
    assert passed == {
        "PATH": runner.env["PATH"],
        "SESSION_KEY": "0a $HOME `id`",
        "IPV6_ENABLED": "false",
    }


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT])
def test_signal_is_forwarded_and_last_lines_are_kept(
    runner: Runner, number: signal.Signals
) -> None:
    runner.fake(
        "trap 'sleep 0.3; echo last; exit 5' TERM\necho ready\nwhile :; do sleep 0.05; done"
    )
    process = runner.start()
    deadline = time.monotonic() + 10
    while not runner.audit.exists() or not runner.audit.read_text(encoding="utf-8"):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    process.send_signal(number)
    # 두 번 와도 게이트웨이가 끝날 때까지 기다린다.
    time.sleep(0.1)
    process.send_signal(number)
    out, _ = process.communicate(timeout=10)
    assert (process.returncode, out) == (5, "ready\nlast\n")
    assert runner.audit.read_text(encoding="utf-8") == "ready\nlast\n"
