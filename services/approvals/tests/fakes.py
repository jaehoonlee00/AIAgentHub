"""시험용 가짜 OPA와 가짜 실행 서비스, 가짜 Keycloak. 진짜처럼 HTTP로 답한다.

가짜 OPA는 contracts/policy/의 물음과 판정을, 가짜 실행 서비스는
contracts/approvals/writer.openapi.yaml을 따른다. 진짜 정책은 integration 시험이 붙인다.
가짜 Keycloak은 공개 키만 내주고, 그 키로 서명한 로그인 토큰을 만든다. 키는 시험마다 만든다.
"""

import base64
import json
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jsonschema import Draft202012Validator
from jwt.algorithms import RSAAlgorithm

ROOT = Path(__file__).resolve().parents[3]
DATA_VERSION = "ab" * 32
FINISHED_AT = "2026-12-30T02:00:00.5Z"
CLOSE = object()  # 답하지 않고 연결을 끊는다
type Answer = tuple[int, Any] | object | None


class _Server:
    """스레드에서 도는 HTTP 서버. handle이 (상태, 본문)이나 CLOSE를 돌려준다."""

    location = "/"  # 302로 답할 때 가리키는 자리

    def __init__(self) -> None:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _serve(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                answer = fake.handle(self.command, self.path, json.loads(raw) if raw else None)
                if answer is CLOSE:
                    self.close_connection = True
                    return
                assert isinstance(answer, tuple)
                status, body = answer
                payload = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
                self.send_response(status)
                kind = "application/json" if status == 200 else "application/problem+json"
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(payload)))
                if status == 302:
                    self.send_header("Location", fake.location)
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = do_PUT = _serve

            def log_message(self, format: str, *args: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> Any:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def handle(self, method: str, path: str, body: Any) -> Answer:
        raise NotImplementedError


class FakeOpa(_Server):
    """정해진 자료로 decide, list, view에 답한다. script로 답을 바꾼다.

    owns는 사람마다 책임지는 부서다. 없는 이름은 not_permitted다(ADR-T087-01).
    """

    def __init__(self) -> None:
        super().__init__()
        schema = json.loads((ROOT / "contracts/policy/input.schema.json").read_text("utf-8"))
        self._input = Draft202012Validator(schema)
        self.reset()

    def reset(self) -> None:
        self.owns: dict[str, list[str]] = {
            "fin-kim": [],
            "lead-choi": ["영업1팀"],
            "lead-park": ["영업2팀"],
            "lead-yoon": ["영업3팀"],
            "staff-jung": [],
        }
        # 자료의 방식. token이면 owns를 읽지 않고 물음의 subject에 실린 값으로만 답한다.
        self.source = "policy_data"
        self.script: Callable[[str, Any], Answer] | None = None
        self.asked: list[dict[str, Any]] = []
        self.broken: list[str] = []  # 계약에 맞지 않는 물음. 시험이 비어 있는지 본다

    def handle(self, method: str, path: str, body: Any) -> Answer:
        rule = path.rsplit("/", 1)[-1]
        question = body.get("input") if isinstance(body, dict) else None
        expected = f"/v1/data/aiagenthub/transfer/{rule}"
        if method != "POST" or path != expected or rule not in ("decide", "list", "view"):
            self.broken.append(f"{method} {path}")
            return 401, {}
        if not isinstance(question, dict) or not self._input.is_valid(question):
            self.broken.append(f"input {rule}")
            return 500, {}
        if question["rule"] != rule:
            self.broken.append(f"input {rule}")
            return 500, {}
        self.asked.append(question)
        if self.script is not None and (answer := self.script(rule, question)) is not None:
            return answer
        return 200, {"result": self.verdict(rule, question)}

    def verdict(self, rule: str, question: Any) -> dict[str, Any]:
        stamp = {"data_version": DATA_VERSION, "identity_source": self.source}

        def deny(reason: str) -> dict[str, Any]:
            return {"allow": False, "reason": reason, **stamp}

        user = question["subject"]["id"]
        if self.source == "token":
            owns = question["subject"].get("owns", [])
        elif user not in self.owns:
            return deny("not_permitted")
        else:
            owns = self.owns[user]
        if rule == "list":
            if not owns:
                return deny("not_budget_owner")
            return {"allow": True, "departments": owns, **stamp}
        stored = question["request"]
        if rule == "view":
            # 단계 1의 자료에는 운영자가 없다. 토큰의 역할로만 온다.
            operator = self.source == "token" and "session_operator" in question["subject"]["roles"]
            if stored is None or not (
                operator or stored["requested_by"] == user or stored["from_department"] in owns
            ):
                return deny("not_related")
            return {"allow": True, **stamp}
        if stored["transfer"]["from_department"] not in owns:
            return deny("not_budget_owner")
        if stored["requested_by"] == user:
            return deny("self_approval")
        return {"allow": True, **stamp}


def problem(status: int, code: str) -> tuple[int, dict[str, Any]]:
    return status, {"type": "about:blank", "title": code, "status": status, "code": code}


class FakeWriter(_Server):
    """신청을 메모리에 두고 실행 서비스처럼 답한다. script로 답을 바꾼다.

    승인의 결과는 outcome이다(executed, failed, approved).
    """

    def __init__(self) -> None:
        super().__init__()
        self.reset()

    def reset(self) -> None:
        self.requests: dict[str, dict[str, Any]] = {}
        self.script: Callable[[str, str, Any], Answer] | None = None
        self.outcome = "executed"
        self.calls: list[tuple[str, str, Any]] = []
        self._next = 0

    @property
    def decisions(self) -> list[tuple[str, str, Any]]:
        """받은 승인과 거절."""
        return [call for call in self.calls if call[0] == "POST"]

    def add(self, **changes: Any) -> dict[str, Any]:
        """승인 대기인 신청 하나를 넣는다. 바탕은 T1(영업2팀에서 영업3팀으로 500,000원)이다."""
        self._next += 1
        alphabet = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
        request: dict[str, Any] = {
            "request_id": f"TRQ-0000000{alphabet[self._next]}",
            "status": "pending",
            "requested_by": "fin-kim",
            "agent": "expense-agent",
            "session_id": str(uuid4()),
            "run_id": str(uuid4()),
            "call_id": str(uuid4()),
            "from_department": "영업2팀",
            "to_department": "영업3팀",
            "expense_item": "국내출장비",
            "quarter": "2026-Q4",
            "amount": 500000,
            "available_at_intake": 3900000,
            "contract_package": "finance-budget",
            "contract_version": "cd" * 32,
            "requested_at": "2026-12-30T01:00:00.000Z",
            "decided_by": None,
            "decided_at": None,
            "decision_id": None,
            "rejection_reason": None,
            "failure_reason": None,
            "applied": False,
        } | changes
        self.requests[str(request["request_id"])] = request
        return request

    def handle(self, method: str, path: str, body: Any) -> Answer:
        self.calls.append((method, path, body))
        if self.script is not None and (answer := self.script(method, path, body)) is not None:
            return answer
        return self.default(method, path, body)

    def default(self, method: str, path: str, body: Any) -> tuple[int, Any]:
        parts = urlsplit(path)
        segments = parts.path.removeprefix("/v1/transfer-requests").strip("/").split("/")
        if segments == [""]:
            query = parse_qs(parts.query)
            (status,) = query["status"]
            found = [
                request
                for request in self.requests.values()
                if request["from_department"] in query["from_department"]
                and request["status"] == status
            ]
            return 200, {"requests": found}
        request = self.requests.get(segments[0])
        if request is None:
            return problem(404, "request_not_found")
        if method == "GET":
            return 200, request
        decided = {
            "decided_by": body["decided_by"],
            "decided_at": datetime.now(UTC).isoformat(),
            "decision_id": body["decision_id"],
        }
        status = request["status"]
        if segments[1] == "reject":
            if status == "pending":
                request |= decided | {"status": "rejected", "rejection_reason": body["reason"]}
            elif status != "rejected":
                return problem(409, "already_decided")
            return 200, request
        if status == "rejected":
            return problem(409, "already_decided")
        if status == "pending":
            if body["decided_by"] == request["requested_by"]:
                return problem(403, "self_approval")
            request |= decided | {"status": "approved"}
        if request["status"] == "approved" and self.outcome != "approved":
            failed = self.outcome == "failed"
            request |= {
                "status": self.outcome,
                "applied": not failed,
                "failure_reason": "insufficient_balance" if failed else None,
                "finished_at": FINISHED_AT,
            }
        return 200, request


ISSUER = "http://127.0.0.1:18080/realms/aiagenthub"
CERTS = "/realms/aiagenthub/protocol/openid-connect/certs"
MOVED_CERTS = "/moved/certs"


class FakeKeycloak(_Server):
    """공개 키를 내준다. published에 든 이름의 키만 답에 싣는다. script로 답을 바꾼다.

    302의 Location이 가리키는 자리는 언제나 진짜 키를 준다. 따라간 쪽은 키를 얻는다.
    """

    location = MOVED_CERTS

    def __init__(self) -> None:
        super().__init__()
        names = ("current", "next", "encryption")
        self.keys = {name: rsa.generate_private_key(65537, 2048) for name in names}
        self.certs = self.url + CERTS
        self.reset()

    def reset(self) -> None:
        self.published = ["current", "encryption"]
        self.script: Callable[[], Answer] | None = None
        self.reads = 0

    def jwk(self, name: str) -> dict[str, Any]:
        public = RSAAlgorithm.to_jwk(self.keys[name].public_key(), as_dict=True)
        public.pop("key_ops", None)
        if name == "encryption":
            return public | {"kid": name, "use": "enc", "alg": "RSA-OAEP"}
        return public | {"kid": name, "use": "sig", "alg": "RS256"}

    def handle(self, method: str, path: str, body: Any) -> Answer:
        assert method == "GET" and path in (CERTS, MOVED_CERTS)
        self.reads += 1
        if path == CERTS and self.script is not None:
            return self.script()
        return 200, {"keys": [self.jwk(name) for name in self.published]}

    def claims(self, user: str = "lead-park", **changes: Any) -> dict[str, Any]:
        """승인 창구에 낸 로그인 토큰의 클레임. 값이 None인 것은 뺀다."""
        now = int(time.time())
        claims = {
            "exp": now + 300,
            "iat": now,
            "jti": str(uuid4()),
            "iss": ISSUER,
            "aud": ["aiagenthub-approvals", "aiagenthub"],
            "sub": str(uuid4()),
            "typ": "Bearer",
            "azp": "aiagenthub-desk",
            "sid": str(uuid4()),
            "preferred_username": user,
            "aiagenthub_owns": ["영업2팀"],
        } | changes
        return {key: value for key, value in claims.items() if value is not None}

    def sign(self, claims: Any, *, key: str = "current", kid: Any = None) -> str:
        """클레임이 무엇이든 그대로 서명한다. 형식이 틀린 토큰도 만들 수 있다."""
        body = claims if isinstance(claims, bytes) else json.dumps(claims).encode("utf-8")
        headers = {"kid": kid or key, "typ": "JWT"}
        return jwt.PyJWS().encode(body, self.keys[key], algorithm="RS256", headers=headers)

    def token(self, user: str = "lead-park", **changes: Any) -> str:
        return self.sign(self.claims(user, **changes))


def b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")
