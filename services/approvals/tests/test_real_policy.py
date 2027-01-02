"""받은 OPA 실행 파일과 진짜 정책(packages/policy/)을 승인 창구에 붙여 본다.

사용자 일곱과 정책에 없는 이름의 decide와 list가 docs/prd/prd-m3.md 4.3절과 같은지 확인한다.
view는 ADR-0019의 세 사람에게만 열리는지 본다.
실행 서비스는 가짜다. make check-integration이 OPA_BIN을 넘겨준다.
"""

import hashlib
import http.client
import json
import os
import subprocess
import time
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from .conftest import ROOT, Desk, closed_port, open_desk, refusal
from .fakes import FakeKeycloak, FakeWriter

pytestmark = pytest.mark.integration

POLICY = ROOT / "packages/policy"
# contracts/policy/README.md의 "OPA를 띄우는 방법". 정책 디렉터리 전체가 아니라 이 셋만 넘긴다.
POLICY_PATHS = ("transfer.rego", "authz.rego", "data")
START_SECONDS = 20
LIST = "/v1/transfer-requests"
NOBODY = "ops-han"  # 정책의 자료에 없는 이름

# 사용자: (책임지는 부서, 그 부서가 없을 때 목록의 사유). PRD 4.3절의 표다.
USERS = {
    "fin-kim": (None, "not_budget_owner"),
    "lead-choi": ("영업1팀", None),
    "lead-park": ("영업2팀", None),
    "lead-yoon": ("영업3팀", None),
    "lead-seo": ("개발1팀", None),
    "lead-moon": ("개발2팀", None),
    "staff-jung": (None, "not_budget_owner"),
    NOBODY: (None, "not_permitted"),
}


def start_opa(paths: tuple[str, ...]) -> Iterator[str]:
    port = closed_port()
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
        command, cwd=POLICY, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )
    try:
        deadline = time.monotonic() + START_SECONDS
        while True:
            if process.poll() is not None:
                assert process.stderr is not None
                pytest.fail(f"OPA가 뜨지 않았다: {process.stderr.read().decode()[-2000:]}")
            try:
                # 세션의 프록시 설정을 타지 않게 http.client로 직접 붙는다.
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                connection.request("GET", "/health")
                healthy = connection.getresponse().status == 200
                connection.close()
                if healthy:
                    break
            except OSError:
                pass
            if time.monotonic() > deadline:
                pytest.fail("OPA가 20초 안에 뜨지 않았다")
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


@pytest.fixture(scope="module")
def token_opa_url() -> Iterator[str]:
    yield from start_opa(("transfer.rego", "authz.rego", "data-token"))


@pytest.fixture
async def desk(opa_url: str, writer: FakeWriter, tmp_path: Path) -> AsyncIterator[Desk]:
    async for opened in open_desk(opa_url, writer.url, tmp_path / "records" / "approvals.jsonl"):
        yield opened


def data_version() -> str:
    org = json.loads((POLICY / "data/aiagenthub/org/data.json").read_text("utf-8"))
    text = json.dumps(org, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def test_the_table_covers_every_user_in_the_policy_data() -> None:
    org = json.loads((POLICY / "data/aiagenthub/org/data.json").read_text("utf-8"))
    assert set(org["users"]) == set(USERS) - {NOBODY}
    expected = {user: [owns] if owns else [] for user, (owns, _) in USERS.items()}
    del expected[NOBODY]
    assert {user: entry["owns"] for user, entry in org["users"].items()} == expected


@pytest.mark.parametrize("user", USERS)
async def test_everyone_lists_only_what_their_department_sends(
    desk: Desk, writer: FakeWriter, user: str
) -> None:
    by_department = {
        department: writer.add(from_department=department, to_department="영업3팀")
        for department in ("영업1팀", "영업2팀", "개발1팀", "개발2팀")
    }
    by_department["영업3팀"] = writer.add(from_department="영업3팀", to_department="영업1팀")
    department, reason = USERS[user]
    response = await desk.call("GET", LIST, user)
    if department is None:
        assert refusal(response) == (403, "not_permitted", reason)
        assert writer.calls == []
    else:
        assert response.json() == {"requests": [by_department[department]]}


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("user", USERS)
async def test_only_the_owner_of_the_sending_department_decides(
    desk: Desk, writer: FakeWriter, user: str, action: str
) -> None:
    """fin-kim이 낸 신청을 보내는 부서마다 하나씩 두고, 사용자 하나가 모두 결정해 본다."""
    department, _ = USERS[user]
    for sending in ("영업1팀", "영업2팀", "영업3팀", "개발1팀", "개발2팀"):
        receiving = "영업1팀" if sending == "영업3팀" else "영업3팀"
        stored = writer.add(from_department=sending, to_department=receiving)
        response = await desk.decide(action, stored["request_id"], user)
        if sending == department:
            assert response.status_code == 200, (sending, response.text)
            assert response.json()["decided_by"] == user
        else:
            denial = "not_permitted" if user == NOBODY else "not_budget_owner"
            assert refusal(response) == (403, "not_permitted", denial), sending
            assert writer.requests[stored["request_id"]]["status"] == "pending"
    assert len(writer.decisions) == (0 if department is None else 1)
    attempts = [record for record in desk.records() if record["kind"] == "attempt"]
    assert len(attempts) == 5
    # 자료의 판은 OPA가 준 것을 옮겨 적는다. 파일에서 계산한 값과 같다.
    assert {attempt["policy"]["data_version"] for attempt in attempts} == {data_version()}


@pytest.mark.parametrize("action", ["approve", "reject"])
async def test_nobody_decides_their_own_request(
    desk: Desk, writer: FakeWriter, action: str
) -> None:
    """AC-M3-06. lead-choi가 영업1팀에서 보내는 신청을 스스로 내면 자기는 결정하지 못한다."""
    cell = {"from_department": "영업1팀", "expense_item": "해외출장비", "amount": 400000}
    own = writer.add(requested_by="lead-choi", **cell)
    others = writer.add(requested_by="fin-kim", **cell)
    response = await desk.decide(action, own["request_id"], "lead-choi")
    assert refusal(response) == (403, "not_permitted", "self_approval")
    assert writer.decisions == []
    # 책임자가 아닌 사람에게는 자기 신청이라는 것보다 책임자가 아니라는 것이 먼저다.
    mine = writer.add(requested_by="fin-kim")
    response = await desk.decide(action, mine["request_id"], "fin-kim")
    assert refusal(response) == (403, "not_permitted", "not_budget_owner")
    response = await desk.decide(action, others["request_id"], "lead-choi")
    assert response.status_code == 200
    assert response.json()["status"] == ("executed" if action == "approve" else "rejected")


async def test_a_request_that_does_not_exist_with_the_real_policy(desk: Desk) -> None:
    missing = f"{LIST}/TRQ-ZZZZZZZZ"
    assert refusal(await desk.call("GET", missing, "lead-seo")) == (404, "request_not_found", None)
    for user, reason in (("staff-jung", "not_budget_owner"), (NOBODY, "not_permitted")):
        response = await desk.call("POST", f"{missing}/approve", user)
        assert refusal(response) == (403, "not_permitted", reason)


# 단계 2. 부서는 로그인 토큰에서 오고 자료(data-token/)에는 한도만 있다.


async def by_token(desk: Desk, token: str, method: str, path: str) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"}
    return await desk.call(method, path, user=None, headers=headers)


async def test_the_departments_in_the_token_decide_with_the_token_data(
    token_opa_url: str, writer: FakeWriter, keycloak: FakeKeycloak, tmp_path: Path
) -> None:
    """AC-M3-26. 코드와 정책의 파일은 그대로이고 토큰의 부서만 다르다."""
    log = tmp_path / "records" / "approvals.jsonl"
    async for desk in open_desk(token_opa_url, writer.url, log, keycloak.certs):
        stored = writer.add()
        path = f"{LIST}/{stored['request_id']}/approve"
        denied = (403, "not_permitted", "not_budget_owner")
        for owns in (None, [], ["영업1팀"], ["영업2팀 "]):
            token = keycloak.token("lead-park", aiagenthub_owns=owns)
            assert refusal(await by_token(desk, token, "POST", path)) == denied
        own = keycloak.token("fin-kim")  # 신청한 사람이 부서의 책임자가 됐다
        assert refusal(await by_token(desk, own, "POST", path)) == (
            403,
            "not_permitted",
            "self_approval",
        )
        token = keycloak.token("someone-new", aiagenthub_owns=["영업1팀", "영업2팀"])
        listed = await by_token(desk, token, "GET", LIST)
        assert listed.json() == {"requests": [stored]}
        approved = await by_token(desk, token, "POST", path)
        assert (approved.status_code, approved.json()["decided_by"]) == (200, "someone-new")


@pytest.mark.parametrize("owns", [["영업2팀"], None], ids=["부서가 있다", "부서를 뺐다"])
async def test_a_login_with_the_policy_data_is_closed(
    opa_url: str, writer: FakeWriter, keycloak: FakeKeycloak, tmp_path: Path, owns: Any
) -> None:
    """자료에는 lead-park가 영업2팀의 책임자로 있다. 그 자료의 허용을 쓰지 않는다."""
    log = tmp_path / "records" / "approvals.jsonl"
    async for desk in open_desk(opa_url, writer.url, log, keycloak.certs):
        stored = writer.add()
        token = keycloak.token("lead-park", aiagenthub_owns=owns)
        closed = (503, "policy_unavailable", None)
        assert refusal(await by_token(desk, token, "GET", LIST)) == closed
        path = f"{LIST}/{stored['request_id']}/approve"
        assert refusal(await by_token(desk, token, "POST", path)) == closed
        assert writer.decisions == []


# 처리 기록(view)


async def test_only_the_requester_and_the_owner_see_the_trail(
    desk: Desk, writer: FakeWriter
) -> None:
    """단계 1의 자료에는 운영자가 없다. 신청한 사람과 보내는 부서의 책임자만 본다."""
    stored = writer.add()
    missing = await desk.trail("TRQ-ZZZZZZZZ", "fin-kim")
    for user in USERS:
        response = await desk.trail(stored["request_id"], user)
        if user in ("fin-kim", "lead-park"):
            assert response.json()["request"] == stored
        else:
            assert (response.status_code, response.content) == (404, missing.content)


async def test_the_login_decides_who_sees_the_trail(
    token_opa_url: str, writer: FakeWriter, keycloak: FakeKeycloak, tmp_path: Path
) -> None:
    """AC-M4-09의 여섯 사람. 운영자는 토큰의 역할로 온다."""
    seen = {"fin-kim", "lead-park", "ops-han"}
    people: dict[str, dict[str, Any]] = {
        "fin-kim": {"aiagenthub_roles": ["finance_officer"], "aiagenthub_owns": None},
        "lead-park": {"aiagenthub_owns": ["영업2팀"]},
        "ops-han": {"aiagenthub_roles": ["session_operator"], "aiagenthub_owns": None},
        "lead-yoon": {"aiagenthub_owns": ["영업3팀"]},
        "lead-choi": {"aiagenthub_owns": ["영업1팀"]},
        "staff-jung": {"aiagenthub_owns": None},
    }
    log = tmp_path / "records" / "approvals.jsonl"
    async for desk in open_desk(token_opa_url, writer.url, log, keycloak.certs):
        path = f"{LIST}/{writer.add()['request_id']}/trail"
        for user, claims in people.items():
            token = keycloak.token(user, **claims)
            missing = await by_token(desk, token, "GET", f"{LIST}/TRQ-ZZZZZZZZ/trail")
            assert refusal(missing) == (404, "request_not_found", None)
            response = await by_token(desk, token, "GET", path)
            assert response.status_code == (200 if user in seen else 404)
            if user not in seen:
                assert response.content == missing.content


async def test_the_trail_is_closed_to_a_login_with_the_policy_data(
    opa_url: str, writer: FakeWriter, keycloak: FakeKeycloak, tmp_path: Path
) -> None:
    log = tmp_path / "records" / "approvals.jsonl"
    async for desk in open_desk(opa_url, writer.url, log, keycloak.certs):
        for request_id in (writer.add()["request_id"], "TRQ-ZZZZZZZZ"):
            answer = await by_token(
                desk, keycloak.token("lead-park"), "GET", f"{LIST}/{request_id}/trail"
            )
            assert refusal(answer) == (503, "policy_unavailable", None)
