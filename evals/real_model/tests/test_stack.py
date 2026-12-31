"""평가 구성을 바꾸는 순서. Docker 없이 compose 호출을 가짜로 바꿔 본다.

gateway와 contract-check의 규칙이 갈린 채 끝나지 않는지가 요점이다(ADR-T045-01, PR 69의 보안 검토).
"""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from evals.real_model import stack as module
from evals.real_model.criteria import CHANGED, M2
from evals.real_model.stack import CannotRun, EvalStack


class Compose:
    """compose()를 대신한다. 부른 것을 적고, 정해 둔 호출만 실패시킨다."""

    def __init__(self, tmp_path: Path) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.fail: set[str] = set()
        self.traces = ""
        self.config = tmp_path / "config.test.yaml"
        self.config.write_text("rules: test\n", encoding="utf-8")
        self.expected = hashlib.sha256(self.config.read_bytes()).hexdigest()
        self.seen = {"gateway": self.expected, "contract-check": self.expected}

    def __call__(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess:
        words = tuple(word for word in args if word not in ("-f", module.OVERLAY))
        self.calls.append(words)
        code, out = 0, ""
        if {words[0], " ".join(words[:2]), " ".join(words[:3])} & self.fail:
            code = 1
        elif words[:2] == ("port", "approvals"):
            out = "127.0.0.1:8010\n"
        elif "psql" in " ".join(words):
            out = json.dumps([{"session_id": "one"}, {"session_id": "two"}])
        elif "printenv" in words:
            out = self.traces if module.TRACES in words else "HTTPS_PROXY="
        elif "sha256sum" in words:
            out = f"{self.seen[words[2]]}  {words[-1]}\n"
        elif words[0] == "logs":
            version = module.load_packages(module.CONTEXT_PACKAGES)[module.PACKAGE].version
            out = json.dumps({"event": "context.loaded", "version": version}) + "\n"
        return subprocess.CompletedProcess(args, code, out, "꺼졌다")

    def names(self) -> list[str]:
        return [" ".join(call[:2]) if call[0] in ("stop", "rm") else call[0] for call in self.calls]


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Compose:
    fake = Compose(tmp_path)
    monkeypatch.setattr(module, "compose", fake)
    monkeypatch.setattr(module, "GATEWAY_CONFIG", fake.config)
    monkeypatch.setattr(module, "AGENT_DEFS", tmp_path / "agent-defs")
    monkeypatch.setattr(module, "CONTEXT_PACKAGES", tmp_path / "context-packages")
    monkeypatch.setattr(module, "missing_variables", lambda: [])
    return fake


def stops_gateway_last(fake: Compose) -> bool:
    return fake.calls[-1][-2:] == ("stop", "gateway")


def test_start_recreates_the_pair_together_and_compares(fake: Compose) -> None:
    stack = EvalStack()
    stack.start()
    assert stack.touched
    assert fake.names()[2:] == ["stop gateway", "rm --stop", "up", "exec", "exec"] + [
        "logs"
    ] * 4 + ["run"]
    up = next(call for call in fake.calls if call[0] == "up")
    assert "--force-recreate" in up
    # 정책과 패키지는 시작할 때 한 번 읽는다. 그것을 읽는 서비스를 모두 새로 만든다.
    readers = {"contract-check", "expense-ledger", "expense-ledger-writer", "runtime"}
    assert {"gateway", "opa"} | readers <= set(up)
    assert {call[-1] for call in fake.calls if call[0] == "logs"} == readers
    # 처음의 원장에서 시작한다.
    assert fake.calls[-1][-3:] == ("python", "-m", "aiagenthub_db.reset_transfers")


def test_reads_the_requests_of_one_session_and_finds_the_desk(fake: Compose) -> None:
    stack = EvalStack()
    assert stack.transfer_requests("two") == [{"session_id": "two"}]
    assert stack.desk.url == "http://127.0.0.1:8010"
    fake.fail.add("port approvals")
    with pytest.raises(CannotRun, match="승인 창구"):
        _ = stack.desk


def test_changing_the_package_never_restarts_contract_check_alone(fake: Compose) -> None:
    stack = EvalStack()
    stack.start()
    fake.calls.clear()
    assert stack.use(M2) == stack.package_version()
    assert fake.calls == []
    stack.use(CHANGED)
    assert "restart" not in fake.names()
    assert fake.names()[:5] == ["stop gateway", "rm --stop", "up", "exec", "exec"]
    fake.calls.clear()
    stack.restore()
    assert "restart" not in fake.names()
    assert fake.names()[:3] == ["stop gateway", "rm --stop", "up"]


@pytest.mark.parametrize(
    "failing", ["stop gateway", "up", "rm", "exec -T contract-check", "exec -T gateway"]
)
def test_failure_on_the_way_stops_the_gateway(fake: Compose, failing: str) -> None:
    stack = EvalStack()
    stack.start()
    fake.calls.clear()
    fake.fail.add(failing)
    # 새로 만들다 끊겨 둘이 다른 설정을 보게 된 때.
    fake.seen["contract-check"] = "0" * 64
    with pytest.raises(CannotRun, match="확인하지 못했다"):
        stack.use(CHANGED)
    assert stops_gateway_last(fake)


def test_failed_up_with_the_same_config_reports_the_failure(fake: Compose) -> None:
    stack = EvalStack()
    fake.fail.add("up")
    with pytest.raises(CannotRun, match="docker compose up"):
        stack.start()
    # 둘이 같은 시험 설정을 보면 멈추지 않는다. 견주기는 했다.
    assert [call for call in fake.calls if "sha256sum" in call]
    assert not stops_gateway_last(fake)


@pytest.mark.parametrize("service", ["gateway", "contract-check"])
def test_different_config_stops_the_gateway(fake: Compose, service: str) -> None:
    fake.seen[service] = "f" * 64
    with pytest.raises(CannotRun, match="gateway를 멈췄다"):
        EvalStack().start()
    assert stops_gateway_last(fake)


def test_does_not_touch_a_stack_that_sends_traces(fake: Compose) -> None:
    fake.traces = "http://langfuse-web:3000/api/public/otel/v1/traces\n"
    stack = EvalStack()
    with pytest.raises(CannotRun, match="트레이스"):
        stack.start()
    assert not stack.touched
    assert not {"stop", "rm", "up"} & {call[0] for call in fake.calls}


def test_refuses_an_eval_agent_named_like_a_production_one(
    fake: Compose, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "root"
    for path in ("packages/agent-defs/expense-agent", "evals/agent-defs/expense-agent"):
        (root / path).mkdir(parents=True)
    monkeypatch.setattr(module, "ROOT", root)
    stack = EvalStack()
    with pytest.raises(CannotRun, match="expense-agent"):
        stack.start()
    assert not stack.touched


def test_says_so_when_the_gateway_could_not_be_stopped(fake: Compose) -> None:
    fake.fail |= {"up", "stop gateway"}
    fake.seen["gateway"] = "0" * 64
    with pytest.raises(CannotRun, match="멈추지 못했다"):
        EvalStack().start()


def test_keeps_the_first_failure_in_the_message(fake: Compose) -> None:
    fake.fail.add("up")
    fake.seen["gateway"] = "0" * 64
    with pytest.raises(CannotRun, match="docker compose up"):
        EvalStack().start()
