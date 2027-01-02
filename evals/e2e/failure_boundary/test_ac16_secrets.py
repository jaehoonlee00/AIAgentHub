"""AC-16: 모델 키, 도구 토큰, 서명 키와 그 밖의 비밀은 남는 기록 어디에도 없다.

M2에서 넓혔다(AC-M2-19). 실행에 Q1 한 번과 AC-M2-10의 호출을 더하고, 찾는 곳에 판정 기록 파일,
`app.context_packages`의 내용과 판으로 되찾은 것, `contract-check`의 로그와 환경을 더했다
(docs/architecture/m2.md 7절).

M3에서 다시 넓혔다(AC-M3-22). 실행에 T1의 대화(조회, 신청, 승인, 결과)와 거절 하나, 정책, 통제,
허용 목록이 하나씩 막은 호출, DB가 멈춘 동안의 승인을 더했다. 찾는 곳에는 신청과 전용의 줄,
승인 창구의 기록, 정책의 판정이 든 판정 기록, 새 컨테이너 셋(`opa`, `approvals`,
`expense-ledger-writer`)의 로그를 더했다. 찾는 비밀에는 새 DB 역할 둘의 비밀번호가 든다.

단계 2의 구성에서도 돈다(E2E_STAGE=2, AC-M3-31). 실행에 거부되는 로그인 토큰(만료, 틀린 서명,
다른 발급자, 다른 대상)을 두 서비스에 낸 요청과, 금고의 비밀번호를 바꾼 뒤 옛 값으로 붙다 거절되는
길을 더한다. 찾는 비밀에 로그인 서버의 비밀번호와 클라이언트 비밀, 금고의 토큰, 금고가 내준
비밀번호(바꾸기 전과 뒤), 이 구성에서 받은 모든 로그인 토큰의 머리와 내용과 서명을, 찾는 곳에 두
서비스의 로그와 금고의 감사 기록을 더한다.

M4에서 콘솔의 두 컨테이너(`console`, `api-hop`)의 환경과 로그를 더했다. 실행에는 콘솔에 낸 맞지 않는
코드와 쿠키를 더하고, 찾는 비밀에 그 값들을 더한다. 로그인을 끝까지 하는 길의 로그는 구성 시험
(infra/tests/test_stage2.py)이 본다.
"""

import json
import re
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
import yaml
from aiagenthub_evals import scenarios_m3
from aiagenthub_evals.audit import AuditRecord
from aiagenthub_evals.decisions import decisions_of
from aiagenthub_evals.fake_model import SALES_1, call
from aiagenthub_evals.keycloak import pieces_of, with_claims_changed
from aiagenthub_evals.ledger import TRANSFERS_QUERY
from aiagenthub_evals.logs import find_secrets, log_events
from aiagenthub_evals.scenarios import (
    APPROVE_TOOL,
    LOW_BALANCE,
    LOW_CELL,
    NOT_REQUESTER,
    QUESTIONS,
    REQUESTER,
    conversation,
)
from aiagenthub_evals.scenarios_m3 import APPROVER
from aiagenthub_evals.secret import Secret, bearer, dump_json, lines_of
from aiagenthub_evals.tokens import make_token, token_header

# 비밀이 아닌 글을 질문과 도구 입력에 심는다. 기록에 실제로 남는 글을 찾아내는지 본다.
PLANTED = "planted-marker-7f3a9c51"
# 컨텍스트 패키지의 뜻풀이에 심는 글. 패키지의 내용이 남는 곳을 실제로 뒤지는지 본다.
DEFINED = "defined-marker-4be81d07"
# 거절의 사유. 사람이 쓴 글이라 로그와 승인 창구의 기록에 남기지 않는다(contracts/approvals).
REJECTED = "rejected-marker-91c2f6d8"
# 로그를 남기지 않는 시험용 컨테이너. 다른 서비스의 로그가 비어 있으면 find_secrets가 오류를 낸다.
SILENT = {"fake-model", "fake-model-2", "fake-otlp", "boundary-client"}

# 단계 2에만 있는 콘솔의 두 컨테이너
CONSOLE = {"console", "api-hop"}

# secrets.env에 반드시 있어야 하는 비밀. 찾는 목록은 파일에서 얻으므로 이보다 많을 수 있다.
REQUIRED_SECRETS = {
    "POSTGRES_PASSWORD",
    "RUNTIME_DB_PASSWORD",
    "LEDGER_READER_DB_PASSWORD",
    "LEDGER_INTAKE_DB_PASSWORD",
    "LEDGER_WRITER_DB_PASSWORD",
    "SESSION_KEY",
}
# secrets.env의 비밀이 아닌 값. 여기에 없는 이름은 모두 비밀로 보고 찾는다.
NOT_SECRET = {"TOOL_TOKEN_KEY_ID", "RUNTIME_UID"}
NOT_SECRET_STAGE2 = NOT_SECRET | {"VAULT_GID"}
# 실행 서비스의 환경에서 이름이 자격증명 같은 것. LEDGER_CREDENTIALS_SOURCE는 자격증명이 오는 곳의
# 이름(env, vault)이고 비밀이 아니다. 단계 2의 접속 주소에는 비밀번호가 없다.
WRITER_NAMES = {
    1: {"LEDGER_WRITER_DATABASE_URL", "LEDGER_CREDENTIALS_SOURCE"},
    2: {"LEDGER_DATABASE_TARGET", "LEDGER_CREDENTIALS_SOURCE", "VAULT_TOKEN_FILE"},
}
# 키 디렉터리의 파일. 여기에 없는 것이 생기면 시험이 실패한다. 새 비밀이면 찾는 목록에 넣는다.
KEY_FILES = {"tool-token.pem", "jwks.json"}
VAULT_AUDIT_LOG = "/openbao/logs/audit.log"
# 자격증명을 담는 환경 변수의 이름에 드는 말
CREDENTIAL_NAME = re.compile(r"PASSWORD|SECRET|TOKEN|KEY|CREDENTIAL|DATABASE|AUTH|DSN")
# 파이썬 공식 이미지가 넣는 값. 배포판에 서명한 공개 키의 지문이다.
FROM_THE_IMAGE = {"GPG_KEY"}

# AC-M2-10의 (가)~(자). (가)에서 바꾸는 항목이다(docs/prd/prd-m2.md 5절). (나)와 (다)는 건당 한도
# 아래의 칸에서 본다(docs/prd/prd-m3.md의 AC-M3-07).
TRANSFERS: dict[str, dict[str, Any]] = {
    "가": {},
    "나": LOW_CELL | {"amount": LOW_BALANCE},
    "다": LOW_CELL | {"amount": LOW_BALANCE + 1},
    "라": {"from_department": "영업3팀", "expense_item": "해외출장비"},
    "마": {"to_department": "총무팀"},
    "바": {"to_department": "영업2팀"},
    "사": {"from_department": "개발2팀", "expense_item": "해외출장비"},
    "아": {"expense_item": "출장비"},
    "자": {"to_department": "영업2팀 "},
}


def plant_in_the_definition(package: dict[str, Any]) -> None:
    package["metrics"]["available_balance"]["description"] += f" {DEFINED}"


def contract_uses_execution_balance(package: dict[str, Any]) -> None:
    """AC-M2-10의 변경. 계약의 기준 지표를 집행 잔액으로 바꾼다."""
    [clause] = [
        clause
        for clause in package["contracts"]["budget_transfer"]["clauses"]
        if clause["key"] == "sufficient_balance"
    ]
    clause["metric"] = "execution_balance"


def approve_t1(stack) -> tuple[str, dict[str, Any]]:
    """시연의 대화. T1을 신청하고 승인권자가 승인한 뒤 결과를 묻는다. 세션과 신청 줄을 준다."""
    stack.model.write_script(scenarios_m3.conversation("조회", "신청", "결과"))
    api = stack.api(REQUESTER)
    session_id = api.start(scenarios_m3.QUESTIONS["조회"])
    assert api.wait(session_id)["status"] == "completed"
    api.send(session_id, scenarios_m3.QUESTIONS["신청"])
    assert api.wait(session_id)["status"] == "completed"
    [submitted] = stack.transfer_requests(session_id)
    approved = stack.desk.approve(APPROVER, submitted["request_id"]).request
    assert (approved["status"], approved["applied"]) == ("executed", True)
    api.send(session_id, scenarios_m3.QUESTIONS["결과"])
    assert api.wait(session_id)["status"] == "completed"
    assert stack.executions() == 1
    return session_id, stack.transfer_request(submitted["request_id"])


def names(environment: Secret) -> set[str]:
    """환경 변수의 이름. 값은 버린다."""
    return {line.partition("=")[0] for line in environment.reveal().split("\n") if "=" in line}


def send_rejected_logins(stack, request_id: str) -> tuple[list[Secret], Secret]:
    """거부되는 로그인 토큰을 진입 API와 승인 창구에 낸다. 낸 토큰과 받은 답의 글을 준다.

    까닭마다 하나씩이다. 받는 쪽이 토큰을 읽다가 실패하는 자리라 오류 글에 섞이기 가장 쉽다.
    """
    made = {}
    for client, other, user in (("chat", "desk", REQUESTER), ("desk", "chat", APPROVER)):
        real = stack.keycloak.token(user, client)
        made[client] = {
            "expired": stack.keycloak.expired_token(user, client),
            "signature": with_claims_changed(real, preferred_username="lead-seo"),
            "signature (다른 발급자)": stack.keycloak.foreign_token(),
            "audience": stack.keycloak.token(user, other),
        }
    seen = {name: len(rejections(stack, name)) for name in ("runtime", "approvals")}
    answers: list[Secret] = []
    for token in made["chat"].values():
        # ApiClient는 답의 글을 버리므로 바로 부른다.
        reply = httpx.post(
            f"{stack.api_url}/v1/sessions",
            json={"message": "영업2팀은 얼마나 남았어?"},
            headers={"Authorization": bearer(token).reveal()},
            trust_env=False,
            timeout=30,
        )
        # 헤더는 글로 바꾸면 httpx가 Authorization의 값을 가리므로 목록으로 읽는다.
        # 답에 토큰이 섞였을 때 실패의 출력에 찍히지 않게 감싼다.
        answers.append(Secret(f"{reply.headers.multi_items()}\n{reply.text}"))
        assert (reply.status_code, problem_code(reply)) == (401, "invalid_token")
    path = f"/v1/transfer-requests/{request_id}/approve"
    for token in made["desk"].values():
        answer = stack.desk.call("POST", path, headers={"Authorization": bearer(token)})
        answers.append(dump_json(answer.body))
        assert (answer.status, answer.code) == (401, "invalid_token")
    # 뜻한 까닭으로 거부됐다. 로그는 답보다 조금 늦게 보일 수 있다.
    for service, tokens in (("runtime", made["chat"]), ("approvals", made["desk"])):
        expected = [reason.partition(" ")[0] for reason in tokens]
        deadline = time.monotonic() + 10
        while (found := rejections(stack, service)[seen[service] :]) != expected:
            assert time.monotonic() < deadline, f"{service}: {found}"
            time.sleep(0.2)
    return [token for tokens in made.values() for token in tokens.values()], lines_of(answers)


def send_to_the_console(stack) -> dict[str, Secret]:
    """콘솔에 모르는 코드, state, 쿠키, 확인값을 낸다. 거부되는 자리에서 로그에 섞이기 쉽다."""
    kinds = ("code", "state", "login", "session", "page_key")
    made = {name: Secret(f"console-{name}-{uuid4().hex}") for name in kinds}
    given = {name: value.reveal() for name, value in made.items()}
    back = f"/callback?code={given['code']}&state={given['state']}"
    session = {"Cookie": f"console_session={given['session']}", "X-Console": given["page_key"]}
    # 경로마다 거부하는 코드가 다르다(contracts/console/README.md의 "요청을 받아들이는 규칙").
    for path, headers, expected in (
        (back, {"Cookie": f"console_login={given['login']}"}, 400),
        ("/api/v1/sessions", session, 401),
        ("/desk/v1/transfer-requests", session, 401),
    ):
        reply = httpx.get(
            f"{stack.console_url}{path}",
            headers=headers,
            trust_env=False,
            timeout=30,
        )
        assert reply.status_code == expected
    assert log_events(stack.logs("console"), "login.refused")
    return {f"콘솔에 낸 {name}": value for name, value in made.items()}


def problem_code(reply: httpx.Response) -> str | None:
    """problem의 code. 읽지 못하면 None이다.

    json의 예외는 답의 글을 통째로 찍으므로 내보내지 않는다.
    """
    try:
        return reply.json()["code"]
    except (ValueError, KeyError, TypeError):
        return None


def rejections(stack, service: str) -> list[str]:
    return [line["reason"] for line in log_events(stack.logs(service), "identity.rejected")]


def rotate_all(stack) -> None:
    """금고의 비밀번호 셋을 바꾼다. 서비스는 다음 접속에서 옛 값으로 붙다가 거절되고 다시 읽는다."""
    for role in stack.vault_roles:
        stack.rotate_password(role)


def refused_by_the_database(stack, service: str) -> int:
    """옛 비밀번호로 붙다가 거절된 수."""
    return len(log_events(stack.logs(service), "credentials.connect_failed"))


def stage_two_secrets(stack, local_dir: Path, rejected: list[Secret]) -> dict[str, Secret]:
    """단계 2에서 더 찾는 것. 새 파일이 생기면 실패한다. 새 비밀이면 여기에 넣는다."""
    keycloak, vault = local_dir / "keycloak", local_dir / "vault"
    assert {file.name for file in keycloak.iterdir()} == {
        "admin-password",
        "user-passwords.json",
        "realm.json",  # 저장소의 영역에 아래의 비밀번호를 더한 것
    }
    tokens = {"root-token", "expense-ledger.token", "expense-ledger-writer.token"}
    assert {file.name for file in vault.iterdir()} == tokens
    people = json.loads((keycloak / "realm.json").read_text(encoding="utf-8"))["users"]
    # 이 구성에서 바꾼 뒤의 것만이 아니라 내준 것 전부를 찾는다. 띄울 때 셋, 바꾸며 셋이다.
    passwords = stack.vault_passwords_issued
    assert len(set(passwords)) >= 6
    assert {stack.vault_password(role) for role in stack.vault_roles} <= set(passwords)
    # 우리가 로그인하는 두 클라이언트는 공개 클라이언트라 비밀이 없다. 있는 것은 모두 찾는다.
    clients = stack.keycloak.client_secrets()
    assert not clients.keys() & {"aiagenthub-chat", "aiagenthub-desk"}
    assert "aiagenthub" in clients
    return {
        "Keycloak의 관리자": Secret((keycloak / "admin-password").read_text(encoding="ascii")),
        **{f"{p['username']}의 비밀번호": Secret(p["credentials"][0]["value"]) for p in people},
        **{f"금고 {name}": Secret((vault / name).read_text().strip()) for name in tokens},
        "금고의 서비스 토큰 전부": lines_of(stack.vault_tokens_issued),
        "금고가 내준 DB 비밀번호": lines_of(passwords),
        **{f"클라이언트 {name}의 비밀": value for name, value in clients.items()},
        "로그인 토큰": pieces_of(stack.keycloak.issued),
        "거부된 로그인 토큰": pieces_of(rejected),
    }


@pytest.mark.both_stages  # 로그인 토큰과 금고의 비밀은 단계 2에만 있다.
def test_ac16_secrets_are_nowhere(stack) -> None:
    api = stack.api()
    first = stack.package_version()
    stack.model.script([[call("get_budget_status", {**SALES_1, "department": PLANTED})]])
    planted = api.start(f"{PLANTED}의 예산을 알려 줘.")
    assert api.wait(planted)["status"] == "completed"

    # 첫 질문. 원장까지 다녀오는 기본 각본이다.
    requests = stack.model.requests()
    stack.model.reset()
    answered = api.start("영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘.")
    assert api.wait(answered)["status"] == "completed"
    stack.audit(answered, at_least=3)

    # M2의 Q1 한 번. 패키지의 뜻풀이에 글을 심은 새 판으로 묻는다. 하네스가 정의를 붙이고
    # 시맨틱 조회가 원장까지 다녀온다.
    second = stack.edit_package(plant_in_the_definition)
    requests += stack.model.requests()
    stack.model.write_script(conversation("Q1"))
    defined = api.start(QUESTIONS["Q1"])
    assert api.wait(defined)["status"] == "completed"
    [asked] = stack.audit(defined, at_least=1)
    assert (asked.tool, asked.outcome) == ("query_budget_metric", "success")

    # 시연의 전용 T1. 접수, 승인, 실행을 모두 지난다. 단계 2에서는 옛 비밀번호가 거절되는 길로 간다.
    requests += stack.model.requests()
    ledgers = ("expense-ledger", "expense-ledger-writer")
    if stack.stage == 2:
        before = {service: refused_by_the_database(stack, service) for service in ledgers}
        rotate_all(stack)
    moved, executed = approve_t1(stack)
    if stack.stage == 2:
        for service in ledgers:
            assert refused_by_the_database(stack, service) > before[service], service

    # AC-M2-10의 호출. (가)~(자)와 정책이 받아 주지 않는 사람의 이름으로 보낸 (가).
    sent = {name: stack.request_transfer(**changes) for name, changes in TRANSFERS.items()}
    assert [name for name, direct in sent.items() if not direct.is_error] == ["가", "나"]
    denied = stack.request_transfer(user=NOT_REQUESTER)
    # 통제(검사 서비스)와 허용 목록(게이트웨이)이 막는 호출도 하나씩 보낸다.
    unlisted = stack.request_transfer(agent="expense-baseline")
    outside = stack.call_tool(make_token(), APPROVE_TOOL, {"request_id": executed["request_id"]})
    # 거절 하나. 사람이 쓴 사유가 승인 창구와 실행 서비스를 지난다.
    rejected, waiting = (sent[name].content["request_id"] for name in ("가", "나"))
    assert stack.desk.reject(APPROVER, rejected, REJECTED).request["status"] == "rejected"
    # 기준 지표를 바꾼 뒤의 (라). 판이 하나 더 생긴다.
    third = stack.edit_package(contract_uses_execution_balance)
    reached = stack.request_transfer(**TRANSFERS["라"])
    assert not reached.is_error
    # 원장의 PostgreSQL을 멈춘 (가). 접속 정보가 오류 글에 섞이기 쉬운 길이다.
    stack.stop_service("postgres")
    unchecked = stack.request_transfer()
    # 그동안의 승인. 실행 서비스가 쓰기 역할로 접속하지 못한다.
    undecided = stack.desk.approve(APPROVER, waiting)
    assert (undecided.status, undecided.code) == (503, "ledger_unavailable")
    assert "contract_unchecked" in unchecked.text
    stack.start_service("postgres")
    # 틀린 패키지로 검사 서비스가 뜨지 않은 때의 (가)
    path = stack.package_file()
    kept = path.read_text(encoding="utf-8")
    broken = yaml.safe_load(kept)
    broken["metrics"].pop("execution_balance")
    path.write_text(yaml.safe_dump(broken, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert log_events(stack.start_failure("contract-check"), "context.invalid")
    unanswered = stack.request_transfer()
    path.write_text(kept, encoding="utf-8")
    stack.start_service("contract-check")
    refusals = (denied, unlisted, outside, unchecked, unanswered)
    assert [direct.is_error for direct in refusals] == [True] * len(refusals)

    # 거부되는 로그인 토큰. 기다리는 신청을 승인하려 한 것까지 아무것도 바꾸지 않는다(아래).
    rejected_logins, login_answers = (
        send_rejected_logins(stack, waiting) if stack.stage == 2 else ([], Secret(""))
    )
    to_console = send_to_the_console(stack) if stack.stage == 2 else {}

    # 보낸 호출이 뜻한 길로 갔다. 엉뚱한 데서 막혔으면 뒤지는 기록에 그 길이 없다.
    made = [*sent.values(), reached, *refusals]
    records: dict[str | None, AuditRecord] = {}
    # 기록은 응답 뒤에 쓰인다. 앞의 네 세션이 남긴 아홉(1, 3, 1, 4)과 직접 보낸 것을 기다린다.
    for record in stack.audit(at_least=9 + len(made)):
        records[record.call_id] = record
    kinds = {name: records[direct.call_id].refusal for name, direct in sent.items()}
    assert [name for name, refusal in kinds.items() if refusal is None] == ["가", "나"]
    assert {refusal.kind for refusal in kinds.values() if refusal} == {"contract_violation"}
    refusal = records[denied.call_id].refusal
    assert refusal is not None
    assert (refusal.kind, refusal.reason) == ("policy_denied", "not_requester")
    refusal = records[unlisted.call_id].refusal
    assert refusal is not None
    assert (refusal.kind, refusal.reason) == ("control_denied", "not_allowed")
    assert (records[outside.call_id].reason, records[outside.call_id].refusal) == (
        "Authorization",
        None,
    )
    assert records[reached.call_id].outcome == "success"
    stopped, down = records[unchecked.call_id].refusal, records[unanswered.call_id].refusal
    assert stopped is not None and down is not None
    assert stopped.kind == "contract_unchecked"
    assert stopped.reason in ("lookup_failed", "lookup_timeout")
    assert down.kind == "guardrail check failed"
    # 신청마다 뜻한 데서 끝났다. DB가 멈춘 동안의 승인은 아무것도 바꾸지 않았다.
    assert {
        request_id: stack.transfer_request(request_id)["status"]
        for request_id in (executed["request_id"], rejected, waiting)
    } == {executed["request_id"]: "executed", rejected: "rejected", waiting: "pending"}
    assert stack.trail(executed["request_id"]).problems() == []

    # 모델이 받은 키를 오류 글에 되돌려주는 인증 실패
    requests += stack.model.requests()
    stack.model.script(error_status=401)
    refused = api.start("영업2팀은 얼마나 남았어?")
    session = api.wait(refused)
    assert (session["status"], session["runs"][0]["error_code"]) == ("failed", "model_auth_failed")

    requests += stack.model.requests()
    assert {request["status"] for request in requests} == {200, 401}
    assert {request["authorization"] for request in requests} == {bearer(stack.model_key)}

    packages = {row["version"]: row for row in stack.context_packages()}
    assert {first, second, third} <= packages.keys()
    recalled = {
        f"되찾은 패키지 {version[:12]}": stack.recall_package(version) for version in packages
    }
    assert all(
        packages[version]["content"] == stack.recall_package(version) for version in packages
    )
    checker, desk = stack.environment("contract-check"), stack.environment("approvals")
    sources: dict[str, str | bytes | Secret] = {
        "트레이스": stack.otlp.raw(),
        "감사 기록": stack.audit_text(),
        "DB": stack.database_dump(),
        "모델 요청 본문": json.dumps([r["body"] for r in requests], ensure_ascii=False),
        "모델 요청의 주소와 헤더": json.dumps(
            [[r["path"], r["query"], r["headers"]] for r in requests]
        ),
        "판정 기록": stack.decision_text(),
        "app.context_packages": json.dumps(list(packages.values()), ensure_ascii=False),
        **recalled,
        "contract-check 환경": checker,
        "opa 환경": stack.environment("opa"),
        "신청 줄": json.dumps(stack.transfer_requests(), ensure_ascii=False),
        "전용 줄": stack._psql(TRANSFERS_QUERY),
        "승인 창구의 기록": stack.approval_text(),
        "approvals 환경": desk,
        # DB가 멈춘 동안 받은 답. 접속 정보가 오류 글에 섞이면 부른 쪽과 사람에게 먼저 간다.
        "부른 쪽이 받은 답": json.dumps([unchecked.text, unchecked.content], ensure_ascii=False),
        "승인권자가 받은 답": json.dumps(undecided.body, ensure_ascii=False),
    }
    if stack.stage == 2:
        sources["거부된 로그인의 답"] = login_answers
        sources["금고의 감사 기록"] = stack._file("openbao", VAULT_AUDIT_LOG)
        for service in CONSOLE:
            sources[f"{service} 환경"] = stack.environment(service)
    assert SILENT <= set(stack.services())
    for service in stack.services():
        log = stack.logs(service)
        if service not in SILENT or log.strip():
            sources[f"{service} 로그"] = log
    added = {"contract-check", "opa", "approvals", "expense-ledger-writer"}
    added |= CONSOLE if stack.stage == 2 else set()
    searched = set(sources)
    assert {f"{service} 로그" for service in added} <= searched

    # find_secrets를 단언 안에서 바로 부르면 실패할 때 넘긴 비밀과 기록이 찍힌다. 변수로 받는다.
    def where(name: str, value: str, *places: str) -> list[str]:
        """값이 나온 출처의 이름. places를 주면 그 출처만 뒤진다."""
        chosen = {place: sources[place] for place in places or sources}
        return [found.removeprefix(f"{name}: ") for found in find_secrets({name: value}, chosen)]

    # 이 시험의 실행이 들어 있는 기록을 뒤지고 있다.
    for session_id in (planted, answered, defined, moved, refused):
        places = ["트레이스", "DB", "runtime 로그"]
        found = where("세션", session_id, *places)
        assert found == places
    # 정책이나 조항을 본 호출은 판정 기록에 있다. 검사 서비스가 뜨지 않은 때의 것만 없다.
    decisions = stack.decisions()
    for judged in (*sent.values(), denied, reached, unchecked):
        assert len(decisions_of(judged.call_id, decisions)) == 1
        found = where("호출", judged.call_id, "판정 기록")
        assert found == ["판정 기록"]
    # 통제가 막은 것은 검사 서비스의 로그에만, 허용 목록이 막은 것은 감사 기록에만 있다.
    for unjudged in (unlisted, outside, unanswered):
        assert decisions_of(unjudged.call_id, decisions) == []
    found = where("호출", unlisted.call_id, "contract-check 로그")
    assert found == ["contract-check 로그"]
    # 승인과 거절이 지나간 기록과 두 서비스의 로그를 뒤지고 있다. 실행된 전용은 전용 줄에도 있다.
    for request_id in (executed["request_id"], rejected):
        places = ["신청 줄", "승인 창구의 기록", "approvals 로그", "expense-ledger-writer 로그"]
        found = where("신청 번호", request_id, *places)
        assert found == places
    found = where("신청 번호", executed["request_id"], "전용 줄")
    assert found == ["전용 줄"]
    # 사유의 글은 신청 줄에만 있다.
    found = where("사유", REJECTED)
    assert found == ["DB", "신청 줄"]
    found = where("판", third, "contract-check 로그")
    assert found == ["contract-check 로그"]
    assert {"CONTRACT_LOOKUP_URL", "CONTRACT_DECISION_LOG_PATH"} <= names(checker)

    # 오류 글이 섞이기 가장 쉬운, 실패한 모델 호출의 스팬도 들어 있다.
    failed = [span for span in stack.otlp.spans(refused) if span["status"] == "ERROR"]
    assert "chat" in {span["attributes"]["gen_ai.operation.name"] for span in failed}

    # DB 비밀번호와 게이트웨이의 세션 키. 같은 파일의 짧은 값은 비밀이 아니다.
    local_dir = stack.private_key_file.parents[1]
    made_secrets = (local_dir / "secrets.env").read_text(encoding="utf-8")
    pairs = (line.split("=", 1) for line in made_secrets.splitlines() if "=" in line)
    settings = {name: Secret(value) for name, value in pairs}
    not_secret = NOT_SECRET_STAGE2 if stack.stage == 2 else NOT_SECRET
    # 비밀이 아니라고 적은 것만 뺀다. 새 비밀은 저절로 찾는 목록에 든다.
    # 새로 생긴 짧은 값은 find_secrets가 ValueError를 내므로 조용히 지나가지 않는다.
    local = {name: value for name, value in settings.items() if name not in not_secret}
    assert local.keys() >= REQUIRED_SECRETS
    assert settings.keys() >= not_secret
    assert {file.name for file in (local_dir / "keys").iterdir()} == KEY_FILES
    signing_in = stage_two_secrets(stack, local_dir, rejected_logins) if stack.stage == 2 else {}
    directories = {"keycloak", "vault"} if stack.stage == 2 else set()
    assert {file.name for file in local_dir.iterdir()} == {"secrets.env", "keys"} | directories
    secrets = {
        **local,
        **signing_in,
        **to_console,
        "모델 키": stack.model_key,
        "도구 토큰": Secret(token_header()),
        "서명 키": Secret(stack.private_key_file.read_text(encoding="ascii")),
    }
    found = find_secrets(secrets, sources)
    assert found == []

    # 검사 서비스에는 자격증명이 없다. 환경의 값은 위에서 뒤졌고, 여기서는 이름과 붙인 파일을 본다.
    # 대조군. 같은 방법이 자격증명을 가진 runtime에서는 찾아낸다.
    # 승인 창구도 같다. 실행 서비스가 가진 자격증명은 쓰기 역할의 접속 주소 하나다.
    # 콘솔의 두 컨테이너에는 아무것도 없다.
    writer = names(stack.environment("expense-ledger-writer"))
    console = CONSOLE if stack.stage == 2 else set()
    for given, expected in (
        (names(checker), FROM_THE_IMAGE),
        (names(desk), FROM_THE_IMAGE),
        (writer, FROM_THE_IMAGE | WRITER_NAMES[stack.stage]),
        *((names(stack.environment(name)), FROM_THE_IMAGE) for name in sorted(console)),
    ):
        assert {name for name in given if CREDENTIAL_NAME.search(name)} == expected
    runtime = stack.environment("runtime")
    assert {"MODEL_API_KEY", "TOOL_TOKEN_PRIVATE_KEY_FILE"} <= {
        name for name in names(runtime) if CREDENTIAL_NAME.search(name)
    }
    found = find_secrets({"모델 키": stack.model_key}, {"runtime 환경": runtime})
    assert found == ["모델 키: runtime 환경"]
    key_file = "test -e /run/secrets/tool-token.pem && echo yes || echo no"
    assert {
        service: stack._run("exec", "-T", service, "sh", "-c", key_file).stdout.strip()
        for service in ("runtime", "contract-check", "approvals", "expense-ledger-writer", *console)
    } == {
        **dict.fromkeys(console, "no"),
        "runtime": "yes",
        "contract-check": "no",
        "approvals": "no",
        "expense-ledger-writer": "no",
    }

    # 찾는 함수가 듣는지. 질문과 입력에 심은 글은 내용을 남기는 곳에서만 나온다.
    found = where("심은 글", PLANTED)
    assert set(found) == {"트레이스", "감사 기록", "DB", "모델 요청 본문", "gateway 로그"}
    # 패키지에 심은 글은 패키지의 내용을 남기는 곳에서만 나온다. 되찾은 것 가운데서는 심은 뒤의
    # 두 판에만 있다. 심기 전의 판과 앞선 시험이 남긴 판(표는 시험마다 비우지 않는다)에는 없다.
    with_definition = [name for name, content in recalled.items() if DEFINED in content]
    assert set(with_definition) == {f"되찾은 패키지 {version[:12]}" for version in (second, third)}
    assert f"되찾은 패키지 {first[:12]}" in recalled
    found = where("정의에 심은 글", DEFINED)
    kept_in = {"트레이스", "DB", "모델 요청 본문", "app.context_packages"}
    assert set(found) == kept_in | set(with_definition)
    # DB에서는 16진수로 적힌 체크포인트 안의 것도 찾는다.
    in_checkpoint = PLANTED.encode().hex() in str(sources["DB"])
    assert in_checkpoint
    # 찾는 값마다, 어느 출처에 섞여 있어도 찾는다.
    # 실행 중에 쓰인 토큰의 값은 모르므로 새로 만든 토큰으로 본다.
    leaked = {**secrets, "도구 토큰": make_token()}
    for source, content in sources.items():
        text = content.reveal() if isinstance(content, Secret) else content
        data = text.encode() if isinstance(text, str) else text
        for name, value in leaked.items():
            mixed = {source: data + dump_json({"x": value}).reveal().encode()}
            found = find_secrets({name: secrets[name]}, mixed)
            assert found == [f"{name}: {source}"]
    # 여러 줄인 비밀은 줄 하나만 남아도 찾는다. 토큰의 서명, 바꾸기 전의 비밀번호가 그런 줄이다.
    for name in signing_in:
        missed = [
            n
            for n, line in enumerate(secrets[name].reveal().splitlines())
            if not find_secrets({name: secrets[name]}, {"글": line})
        ]
        assert missed == [], name
