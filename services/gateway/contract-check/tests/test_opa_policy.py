"""받은 OPA 실행 파일에 저장소의 진짜 정책을 띄우고 검사 서비스를 붙여 본다.

사용자, 역할, 한도는 정책의 자료(packages/policy/data)에만 있다. 단계 2의 자료(data-token)에는
한도만 있고 역할은 도구 토큰에서 온다. 값은 가짜 원장에 묻는다.
make check-integration이 OPA_BIN을 넘겨준다.
"""

import hashlib
import http.client
import json
import os
import socket
import subprocess
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from .conftest import ROOT, FakeLedger, Service, new_controlled_identity, running, transfer

pytestmark = pytest.mark.integration

POLICY = ROOT / "packages/policy"
# contracts/policy/README.md의 "OPA를 띄우는 방법". 정책 디렉터리 전체가 아니라 이 셋만 넘긴다.
POLICY_PATHS = ("transfer.rego", "authz.rego", "data")
DECISION = Draft202012Validator(
    json.loads(
        (ROOT / "contracts/gateway/contract-decision.schema.json").read_text(encoding="utf-8")
    ),
    format_checker=Draft202012Validator.FORMAT_CHECKER,
)


def data_version() -> str:
    org = json.loads((POLICY / "data/aiagenthub/org/data.json").read_text(encoding="utf-8"))
    text = json.dumps(org, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def start_opa(paths: tuple[str, ...]) -> Iterator[str]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    command = [
        os.environ["OPA_BIN"],
        "run",
        "--server",
        "--addr",
        f"127.0.0.1:{port}",
        "--authorization=basic",
        "--log-format=json",
        "--skip-version-check",
        *paths,
    ]
    process = subprocess.Popen(
        command, cwd=POLICY, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        deadline = time.monotonic() + 20
        while True:
            assert process.poll() is None, "OPA가 뜨지 않았다"
            try:
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                connection.request("GET", "/health")
                ready = connection.getresponse().status == 200
                connection.close()
                if ready:
                    break
            except OSError:
                pass
            assert time.monotonic() < deadline, "OPA가 20초 안에 뜨지 않았다"
            time.sleep(0.1)
        yield f"http://127.0.0.1:{port}"
    finally:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@pytest.fixture(scope="module")
def opa_url() -> Iterator[str]:
    yield from start_opa(POLICY_PATHS)


@pytest.fixture
async def service(ledger: FakeLedger, tmp_path: Path, opa_url: str) -> AsyncIterator[Service]:
    async with running(ledger, tmp_path, policy_url=opa_url) as started:
        yield started


@pytest.fixture(scope="module")
def token_opa_url() -> Iterator[str]:
    yield from start_opa(("transfer.rego", "authz.rego", "data-token"))


async def ask(service: Service, asker: str, **changes: Any) -> Any:
    """asker는 토큰의 사용자다. changes는 도구의 입력을 바꾼다."""
    identity = new_controlled_identity() | {"user": asker}
    return await service.ask(transfer(**changes), identity=identity)


def record_of(service: Service, answer: Any) -> dict[str, Any]:
    record = service.record_of(answer)
    DECISION.validate(record)
    return record


async def test_the_finance_officer_passes_at_the_limit(service: Service) -> None:
    # 한도는 3,000,000원이고 가짜 원장에서 보내는 칸의 가용 잔액은 3,900,000원이다.
    answer = await ask(service, "fin-kim", amount=3_000_000)
    assert answer.passed
    record = record_of(service, answer)
    assert record["outcome"] == "pass"
    # 자료의 판은 OPA가 계산해 준 것을 옮겨 적는다. 파일에서 구한 값과 같다.
    assert record["policy"] == {"outcome": "allow", "data_version": data_version()}
    assert record["clauses"][-1]["observed"] == 3_900_000
    assert len(service.ledger.received) == 1


@pytest.mark.parametrize(
    ("user", "amount", "reason"),
    [
        ("staff-jung", 500_000, "not_requester"),
        ("lead-park", 500_000, "not_requester"),
        # 정책의 자료에 없는 이름. 정의되지 않은 것은 거부다.
        ("nobody-9", 500_000, "not_permitted"),
        ("fin-kim", 3_000_001, "over_limit"),
        # 역할이 없는 사람에게는 한도를 넘었는지 알려 주지 않는다.
        ("staff-jung", 3_000_001, "not_requester"),
    ],
)
async def test_the_policy_denies_before_the_ledger_is_asked(
    service: Service, user: str, amount: int, reason: str
) -> None:
    answer = await ask(service, user, amount=amount)
    assert answer.reason == f"policy_denied {reason}"
    record = record_of(service, answer)
    assert record["outcome"] == "denied"
    assert record["policy"] == {
        "outcome": "deny",
        "reason": reason,
        "data_version": data_version(),
    }
    assert service.ledger.received == []


async def test_roles_slipped_into_the_arguments_are_not_read(service: Service) -> None:
    answer = await ask(
        service,
        "staff-jung",
        amount=500_000,
        subject={"id": "fin-kim", "roles": ["finance_officer"]},
        roles=["finance_officer"],
        user="fin-kim",
    )
    assert answer.reason == "policy_denied not_requester"


@pytest.mark.parametrize(
    ("spelling", "passes"),
    [
        # 정책은 값이 정수인 수를 받는다(ADR-T087-01).
        # 계약의 조항과 도구의 입력(type: integer)도 받는다.
        ("3e6", True),
        ("3000000.0", True),
        ("3000000.5", False),
        ("0.9999999999999999999", False),
        ("3000001.0", False),
        ("0", False),
        ("-1", False),
        ('"3000000"', False),
        ("null", False),
        ("true", False),
        # OPA가 읽지 못하는 수. 판정을 받지 못한 것이고 거부다.
        ("1e999999999", False),
    ],
)
async def test_the_amount_is_judged_as_the_same_value_by_policy_and_contract(
    service: Service, spelling: str, passes: bool
) -> None:
    raw = (
        '{"name":"request_budget_transfer","arguments":{"from_department":"영업2팀",'
        '"to_department":"영업1팀","expense_item":"국내출장비","quarter":"2026-Q4",'
        f'"amount":{spelling}}}}}'
    )
    identity = new_controlled_identity() | {"user": "fin-kim"}
    answer = await service.ask(raw=raw.encode("utf-8"), identity=identity)
    assert answer.passed == passes
    if not passes:
        assert answer.reason is not None and answer.reason.startswith("policy_")
        assert service.ledger.received == []


async def test_the_whole_policy_directory_gives_no_verdict(
    ledger: FakeLedger, tmp_path: Path
) -> None:
    """디렉터리 전체를 넘긴 OPA는 판 없는 기본값을 답한다. 허용으로도 거부로도 읽지 않는다."""
    for url in start_opa((".",)):
        async with running(ledger, tmp_path, policy_url=url) as service:
            answer = await ask(service, "fin-kim", amount=500_000)
            assert answer.reason == "policy_unchecked policy_invalid"
            assert record_of(service, answer)["policy"] == {
                "outcome": "unchecked",
                "reason": "policy_invalid",
            }


# contracts/gateway/README.md의 "다섯 경우가 갈리는 곳". 자료에 재무 담당자로 있는 이름으로 묻는다.
# 자료의 방식을 견주지 않으면 policy_data의 네 줄이 모두 통과한다.
FIVE_CASES = [
    pytest.param({"roles": ["finance_officer"], "owns": []}, None, True, id="역할이 있는 사람"),
    pytest.param(
        {"roles": [], "owns": ["영업2팀"]}, "not_requester", True, id="역할을 뺀 부서 책임자"
    ),
    pytest.param({"roles": [], "owns": []}, "not_requester", True, id="운영자의 재개, exp 뒤"),
    pytest.param({}, "not_requester", False, id="단계 1의 토큰"),
]


@pytest.mark.parametrize(("carried", "denial", "login"), FIVE_CASES)
async def test_the_five_cases_part_where_the_contract_says(
    ledger: FakeLedger,
    tmp_path: Path,
    opa_url: str,
    token_opa_url: str,
    carried: dict[str, Any],
    denial: str | None,
    login: bool,
) -> None:
    identity = new_controlled_identity() | {"user": "fin-kim"} | carried
    async with running(ledger, tmp_path, policy_url=token_opa_url) as service:
        answer = await service.ask(transfer(amount=500_000), identity=dict(identity))
        assert answer.reason == (None if denial is None else f"policy_denied {denial}")
        record_of(service, answer)
    async with running(ledger, tmp_path, policy_url=opa_url) as service:
        answer = await service.ask(transfer(amount=500_000), identity=dict(identity))
        assert answer.reason == ("policy_unchecked policy_invalid" if login else None)
        record_of(service, answer)


async def test_with_token_data_the_name_gives_nothing(
    ledger: FakeLedger, tmp_path: Path, token_opa_url: str
) -> None:
    """자료에 없던 이름도 역할이 실려 오면 신청한다. 한도는 자료의 것이다."""
    officer = {"user": "new-person", "roles": ["finance_officer"], "owns": []}
    nobody = {"user": "fin-kim", "roles": [], "owns": []}
    async with running(ledger, tmp_path, policy_url=token_opa_url) as service:
        for who, changes, expected in (
            (officer, {"amount": 3_000_000}, None),
            (officer, {"amount": 3_000_001}, "policy_denied over_limit"),
            (nobody, {"roles": ["finance_officer"]}, "policy_denied not_requester"),
        ):
            answer = await service.ask(
                transfer(**changes), identity=new_controlled_identity() | who
            )
            assert answer.reason == expected
