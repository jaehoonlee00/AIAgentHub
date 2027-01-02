"""받은 OPA 실행 파일로 정책을 contracts/policy/README.md의 방법대로 띄워 본다.

판정을 묻는 네 경로와 GET /health만 200이고, 자료와 정책을 읽거나 고치는 요청은 401인지 확인한다.
make check-integration이 OPA_BIN을 넘겨준다.
"""

import hashlib
import http.client
import json
import os
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
POLICY = ROOT / "packages/policy"
CONTRACT = ROOT / "contracts/policy"
PINNED = ROOT / "scripts/opa.env"
# README의 "OPA를 띄우는 방법"이 정한 것. 정책 디렉터리 전체가 아니라 이 셋만 읽힌다.
POLICY_PATHS = ("transfer.rego", "authz.rego", "data")
RULES = ("request", "decide", "list", "view")
VIEWED = {"request_id": "TRQ-7K2M9QXA", "requested_by": "fin-kim", "from_department": "영업2팀"}
START_SECONDS = 20


def data_version(org: Any) -> str:
    text = json.dumps(org, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Opa:
    def __init__(self, port: int) -> None:
        self.port = port

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        # 세션의 프록시 설정을 타지 않게 http.client로 직접 붙는다.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            payload = None if body is None else json.dumps(body).encode("utf-8")
            headers = {} if payload is None else {"Content-Type": "application/json"}
            connection.request(method, path, body=payload, headers=headers)
            response = connection.getresponse()
            text = response.read().decode("utf-8")
        finally:
            connection.close()
        try:
            return response.status, json.loads(text)
        except ValueError:
            return response.status, text

    def ask(self, rule: str, question: Any) -> Any:
        status, body = self.call(
            "POST", f"/v1/data/aiagenthub/transfer/{rule}", {"input": question}
        )
        assert status == 200, body
        return body["result"]


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def start(directory: Path, paths: tuple[str, ...]) -> Iterator[Opa]:
    port = free_port()
    command = [
        os.environ["OPA_BIN"],
        "run",
        "--server",
        "--addr",
        f"127.0.0.1:{port}",
        "--authorization=basic",
        "--log-format=json",
        # opa run은 뜰 때 GitHub에 새 판이 있는지 묻는다. 시험에서는 바깥으로 나가지 않게 끈다.
        "--skip-version-check",
        *paths,
    ]
    process = subprocess.Popen(
        command, cwd=directory, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    opa = Opa(port)
    try:
        deadline = time.monotonic() + START_SECONDS
        while True:
            if process.poll() is not None:
                assert process.stderr is not None
                pytest.fail(f"OPA가 뜨지 않았다: {process.stderr.read().decode()[-2000:]}")
            try:
                if opa.call("GET", "/health")[0] == 200:
                    break
            except OSError:
                pass
            if time.monotonic() > deadline:
                pytest.fail("OPA가 20초 안에 뜨지 않았다")
            time.sleep(0.1)
        yield opa
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@pytest.fixture(scope="module")
def opa() -> Iterator[Opa]:
    yield from start(POLICY, POLICY_PATHS)


@pytest.fixture(scope="module")
def org() -> Any:
    return json.loads((POLICY / "data/aiagenthub/org/data.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def result_validator() -> Validator:
    schema = json.loads((CONTRACT / "result.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def examples() -> list[Any]:
    schema = json.loads((CONTRACT / "input.schema.json").read_text(encoding="utf-8"))
    return schema["examples"]


def view(person: str, viewed: Any) -> dict[str, Any]:
    return {"rule": "view", "subject": {"id": person}, "request": viewed}


@pytest.mark.parametrize("viewed", [VIEWED, None], ids=["request", "missing"])
def test_view_questions_match_the_contract(viewed: Any) -> None:
    """아래 시험이 보내는 물음이 계약의 형식이다. 계약의 예에는 view가 없다."""
    schema = json.loads((CONTRACT / "input.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(view("fin-kim", viewed))


def test_binary_is_the_pinned_version() -> None:
    settings = dict(
        line.split("=", 1)
        for line in PINNED.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    output = subprocess.run(
        [os.environ["OPA_BIN"], "version"], capture_output=True, text=True, check=True
    ).stdout
    assert f"Version: {settings['OPA_VERSION']}\n" in output


def test_health_is_open(opa: Opa) -> None:
    assert opa.call("GET", "/health") == (200, {})


@pytest.mark.parametrize("question", examples(), ids=lambda question: question["rule"])
def test_contract_examples_are_answered(
    opa: Opa, org: Any, result_validator: Validator, question: Any
) -> None:
    """계약의 물음 예 셋에 200과 형식에 맞는 허용이 온다. 자료의 판은 파일에서 계산한 값과 같다."""
    result = opa.ask(question["rule"], question)
    result_validator.validate(result)
    assert result["allow"] is True
    assert result["data_version"] == data_version(org)
    if question["rule"] == "list":
        assert result["departments"] == ["영업2팀"]


def test_denials_follow_the_contract(opa: Opa, result_validator: Validator) -> None:
    request, decide, listing = examples()
    asked = [
        ("request", {**request, "subject": {"id": "staff-jung"}}, "not_requester"),
        (
            "request",
            {**request, "arguments": {**request["arguments"], "amount": 3000001}},
            "over_limit",
        ),
        (
            "request",
            {**request, "arguments": {**request["arguments"], "amount": None}},
            "not_permitted",
        ),
        ("request", {**request, "subject": {"id": "ops-han"}}, "not_permitted"),
        ("decide", {**decide, "subject": {"id": "lead-yoon"}}, "not_budget_owner"),
        (
            "decide",
            {**decide, "request": {**decide["request"], "requested_by": "lead-park"}},
            "self_approval",
        ),
        ("list", {**listing, "subject": {"id": "fin-kim"}}, "not_budget_owner"),
    ]
    for rule, question, reason in asked:
        result = opa.ask(rule, question)
        result_validator.validate(result)
        assert (result["allow"], result["reason"]) == (False, reason), question


def test_view_follows_the_contract(opa: Opa, org: Any, result_validator: Validator) -> None:
    """처리 기록은 신청한 사람과 보내는 부서의 책임자가 본다. 단계 1의 자료에는 운영자가 없다."""
    asked: list[tuple[str, Any, str | None]] = [
        ("fin-kim", VIEWED, None),
        ("lead-park", VIEWED, None),
        ("lead-yoon", VIEWED, "not_related"),
        ("staff-jung", VIEWED, "not_related"),
        ("fin-kim", None, "not_related"),
        ("ops-han", VIEWED, "not_permitted"),
        ("fin-kim", {**VIEWED, "from_department": ""}, "not_permitted"),
    ]
    for person, viewed, reason in asked:
        result = opa.ask("view", view(person, viewed))
        result_validator.validate(result)
        assert (result["allow"], result.get("reason")) == (reason is None, reason), person
        assert result["data_version"] == data_version(org)
        assert result["identity_source"] == "policy_data"


def test_forged_roles_in_the_question_are_not_read(opa: Opa) -> None:
    request = examples()[0]
    forged = {"id": "staff-jung", "roles": ["finance_officer"], "owns": ["영업2팀"]}
    assert opa.ask("request", {**request, "subject": forged})["reason"] == "not_requester"
    assert opa.ask("list", {"rule": "list", "subject": forged})["reason"] == "not_budget_owner"


def test_question_without_input_is_denied(opa: Opa) -> None:
    for rule in RULES:
        status, body = opa.call("POST", f"/v1/data/aiagenthub/transfer/{rule}", {})
        assert status == 200
        assert body["result"]["allow"] is False
        assert body["result"]["reason"] == "not_permitted"


CLOSED = [
    # 자료를 읽는다
    ("GET", "/v1/data", None),
    ("GET", "/v1/data/aiagenthub", None),
    ("GET", "/v1/data/aiagenthub/org", None),
    ("GET", "/v1/data/aiagenthub/transfer/request", None),
    ("POST", "/v1/data", {"input": {}}),
    ("POST", "/v1/data/aiagenthub", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/org", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/org/users", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/org", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/roles", {"input": {"subject": {"id": "fin-kim"}}}),
    ("POST", "/v1/data/aiagenthub/transfer/data_version", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/request/allow", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/view/allow", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/viewed", {"input": {"request": VIEWED}}),
    ("GET", "/v1/data/aiagenthub/transfer/view", None),
    ("POST", "/v1/data/system", {"input": {}}),
    ("POST", "/v1/data/system/authz/allow", {"input": {}}),
    ("POST", "/v0/data/aiagenthub/transfer/request", {}),
    ("POST", "/", {}),
    ("POST", "/v1/query", {"query": "data.aiagenthub.org"}),
    ("GET", "/v1/query?q=data.aiagenthub.org", None),
    ("POST", "/v1/compile", {"query": "data.aiagenthub.transfer.request.allow == true"}),
    # 자료를 고친다
    ("PUT", "/v1/data/aiagenthub/org", {"identity_source": "token", "users": {}}),
    ("PUT", "/v1/data/aiagenthub/org/transfer/per_request_limit", 999999999),
    ("PATCH", "/v1/data/aiagenthub/org", [{"op": "remove", "path": "/users"}]),
    ("PATCH", "/v1/data", [{"op": "add", "path": "/x", "value": 1}]),
    ("DELETE", "/v1/data/aiagenthub/org", None),
    # 정책을 읽고 고친다
    ("GET", "/v1/policies", None),
    ("GET", "/v1/policies/transfer.rego", None),
    ("PUT", "/v1/policies/open", "package system.authz\nallow := true"),
    ("DELETE", "/v1/policies/authz.rego", None),
    # 그 밖
    ("GET", "/v1/config", None),
    ("GET", "/v1/status", None),
    ("GET", "/metrics", None),
    ("GET", "/health/live", None),
    ("GET", "/", None),
    # 질의 인자. explain은 판정에 없는 자료를 답에 싣는다
    ("POST", "/v1/data/aiagenthub/transfer/request?explain=full", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/request?metrics=true", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/list?pretty=true", {"input": {}}),
    ("POST", "/v1/data/aiagenthub/transfer/view?explain=full", {"input": {}}),
    ("GET", "/health?bundles=true", None),
]


@pytest.mark.parametrize(("method", "path", "body"), CLOSED, ids=lambda value: str(value)[:60])
def test_everything_else_is_closed(opa: Opa, method: str, path: str, body: Any) -> None:
    assert opa.call(method, path, body)[0] == 401


def test_closed_requests_changed_nothing(opa: Opa, org: Any) -> None:
    """위의 요청을 모두 보낸 뒤에도 판정과 자료의 판이 그대로다."""
    for method, path, body in CLOSED:
        opa.call(method, path, body)
    request = examples()[0]
    result = opa.ask("request", request)
    assert result == {
        "allow": True,
        "data_version": data_version(org),
        "identity_source": "policy_data",
    }
    over = {**request, "arguments": {**request["arguments"], "amount": 3000001}}
    assert opa.ask("request", over)["reason"] == "over_limit"


def test_only_the_named_paths_are_loaded() -> None:
    """README의 세 경로만 넘기면 통제 선언과 시험은 OPA의 자료가 되지 않는다."""
    command = [os.environ["OPA_BIN"], "eval", "--format=json"]
    for name in POLICY_PATHS:
        command += ["--data", name]
    output = subprocess.run(
        [*command, "data"], cwd=POLICY, capture_output=True, text=True, check=True
    ).stdout
    loaded = json.loads(output)["result"][0]["expressions"][0]["value"]
    # system 아래(authz)는 data를 물어도 나오지 않는다.
    assert set(loaded) == {"aiagenthub"}
    assert set(loaded["aiagenthub"]) == {"org", "transfer"}


def test_without_data_the_answer_has_no_version(
    tmp_path: Path, result_validator: Validator
) -> None:
    """자료 없이 뜨면 판이 없는 기본값이 온다.

    형식에 맞지 않아 묻는 쪽이 판정을 받지 못한 것으로 읽는다.
    """
    for name in ("transfer.rego", "authz.rego"):
        (tmp_path / name).symlink_to(POLICY / name)
    for opa in start(tmp_path, ("transfer.rego", "authz.rego")):
        for question in [*examples(), view("fin-kim", VIEWED)]:
            result = opa.ask(question["rule"], question)
            assert result == {"allow": False, "reason": "not_permitted"}
            assert not result_validator.is_valid(result)


def test_the_token_data_judges_by_what_the_question_carries(result_validator: Validator) -> None:
    """단계 2의 자료(data-token/). 역할과 부서는 물음에서, 한도는 자료에서 온다."""
    text = (POLICY / "data-token/aiagenthub/org/data.json").read_text(encoding="utf-8")
    request, decide, listing = examples()
    officer = {"id": "new-person", "roles": ["finance_officer"], "owns": []}
    owner = {"id": "new-person", "roles": [], "owns": ["영업2팀"]}
    known = {"id": "fin-kim"}  # policy_data의 자료에는 재무 담당자로 있다
    operator = {"id": "new-person", "roles": ["session_operator"], "owns": []}
    seen = view("new-person", VIEWED)
    missing = view("new-person", None)
    over = {**request, "arguments": {**request["arguments"], "amount": 3000001}}
    asked: list[tuple[str, Any, Any, str | None]] = [
        ("request", request, officer, None),
        ("request", over, officer, "over_limit"),
        ("request", request, owner, "not_requester"),
        ("request", request, known, "not_requester"),
        ("decide", decide, owner, None),
        ("decide", decide, officer, "not_budget_owner"),
        ("decide", decide, {"id": "lead-park"}, "not_budget_owner"),
        ("list", listing, owner, None),
        ("list", listing, {"id": "lead-park"}, "not_budget_owner"),
        ("view", seen, known, None),
        ("view", seen, owner, None),
        ("view", seen, operator, None),
        ("view", seen, officer, "not_related"),
        ("view", missing, operator, "not_related"),
        ("view", missing, owner, "not_related"),
    ]
    for opa in start(POLICY, ("transfer.rego", "authz.rego", "data-token")):
        for rule, question, subject, reason in asked:
            result = opa.ask(rule, {**question, "subject": subject})
            result_validator.validate(result)
            assert (result["allow"], result.get("reason")) == (reason is None, reason), subject
            assert result["identity_source"] == "token"
            assert result["data_version"] == data_version(json.loads(text))
