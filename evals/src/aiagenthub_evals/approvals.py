"""승인 창구를 승인권자의 신원으로 부르고, 승인 창구의 기록을 읽는다.

약속은 contracts/approvals/에 있다. 단계 1의 신원은 요청에 적는 이름(X-User-Id)이고, 단계 2의 신원은
로그인 토큰이다.
"""

import json
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from jsonschema.exceptions import best_match

from aiagenthub_evals.contracts import validator
from aiagenthub_evals.decisions import Policy
from aiagenthub_evals.secret import Secret, bearer, reveal

PATH = "/v1/transfer-requests"
# 승인 창구는 실행 서비스를 15초 기다린다. 부르는 쪽은 그보다 길게 기다린다(contracts/common.md).
TIMEOUT_SECONDS = 25.0


@dataclass(frozen=True)
class DeskAnswer:
    """승인 창구의 답 하나. 받아들여졌으면 신청(이나 목록)이, 아니면 code와 reason이 있다."""

    status: int  # HTTP 상태
    body: Any = field(repr=False)

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def request(self) -> dict[str, Any]:
        """지금의 신청(TransferRequest). 받아들여지지 않았으면 AssertionError다."""
        assert self.ok and "request_id" in self.body, f"신청을 받지 못했다: {self.problem}"
        return self.body

    @property
    def requests(self) -> list[dict[str, Any]]:
        """목록의 신청. 접수한 순서다. 목록을 받지 못했으면 AssertionError다."""
        assert self.ok and "requests" in self.body, f"목록을 받지 못했다: {self.problem}"
        return self.body["requests"]

    @property
    def code(self) -> str | None:
        """거부의 code. 받아들여졌으면 None이다."""
        return None if self.ok or not isinstance(self.body, dict) else self.body.get("code")

    @property
    def reason(self) -> str | None:
        """정책이 거부한 사유(not_budget_owner 등). 없으면 None이다."""
        return None if self.ok or not isinstance(self.body, dict) else self.body.get("reason")

    @property
    def problem(self) -> str:
        """실패한 단언에 찍을 글. 상태, code, reason뿐이다."""
        return f"{self.status} {self.code} {self.reason}"


class ApprovalDesk:
    """승인 창구의 클라이언트. 사람은 부를 때마다 이름으로 준다.

    login을 주면 그 사람의 로그인 토큰으로, 주지 않으면 이름(X-User-Id)으로 부른다.
    """

    def __init__(self, url: str, login: Callable[[str], Secret] | None = None) -> None:
        self.url, self._login = url.rstrip("/"), login
        self._http = httpx.Client(base_url=self.url, trust_env=False, timeout=TIMEOUT_SECONDS)

    def list(self, user: str, status: str | None = None) -> DeskAnswer:
        """user가 결정할 수 있는 신청의 목록. status를 빼면 승인 대기다."""
        return self.call("GET", PATH, user, params=None if status is None else {"status": status})

    def show(self, user: str, request_id: str) -> DeskAnswer:
        return self.call("GET", f"{PATH}/{request_id}", user)

    def trail(self, user: str, request_id: str) -> DeskAnswer:
        """처리 기록. 받아들여졌으면 body가 다섯 단계다. 견줄 값은 transfer_trail로 따로 잇는다."""
        return self.call("GET", f"{PATH}/{request_id}/trail", user)

    def approve(self, user: str, request_id: str) -> DeskAnswer:
        """승인한다. 200이어도 실행됐는지는 답의 status와 applied로 본다."""
        return self.call("POST", f"{PATH}/{request_id}/approve", user)

    def reject(self, user: str, request_id: str, reason: str) -> DeskAnswer:
        return self.call("POST", f"{PATH}/{request_id}/reject", user, body={"reason": reason})

    def call(
        self,
        method: str,
        path: str,
        user: str | None = None,
        *,
        headers: Mapping[str, str | Secret] | None = None,
        params: dict[str, str] | None = None,
        body: Any = None,
    ) -> DeskAnswer:
        """요청을 그대로 보낸다. 신원 없이, 또는 토큰을 실어 보낼 때 headers를 쓴다.

        토큰은 {"Authorization": bearer(토큰)}으로 준다. user와 함께 주면 headers의 것이 앞선다.
        """
        identity: dict[str, str | Secret] = {}
        if user is not None:
            identity = (
                {"X-User-Id": user}
                if self._login is None
                else {"Authorization": bearer(self._login(user))}
            )
        sent = {name: reveal(value) for name, value in {**identity, **(headers or {})}.items()}
        response = self._http.request(method, path, headers=sent, params=params, json=body)
        try:
            return DeskAnswer(response.status_code, response.json())
        except ValueError:
            return DeskAnswer(response.status_code, response.text)

    def command(self, user: str, *arguments: str, as_json: bool = True) -> "CommandResult":
        """승인권자의 명령을 이 컴퓨터에서 부른다(python -m aiagenthub_approvals.cli).

        arguments는 list, show <번호>, approve <번호>, reject <번호> --reason <사유>다.
        as_json을 끄면 사람이 읽는 글로 나온다(AC-M3-16의 "명령 하나").
        """
        command = [sys.executable, "-m", "aiagenthub_approvals.cli", "--url", self.url]
        with self.identity_options(user) as identity:
            command += [*identity, *(["--json"] if as_json else []), *arguments]
            done = subprocess.run(command, capture_output=True, text=True, timeout=60)
        return CommandResult(done.returncode, done.stdout, done.stderr)

    @contextmanager
    def identity_options(self, user: str) -> Generator[tuple[str, str]]:
        """명령에 신원을 주는 인자. 토큰은 인자에 적지 않고 with 동안만 있는 파일로 준다."""
        if self._login is None:
            yield "--user", user
            return
        with tempfile.NamedTemporaryFile("w", encoding="ascii") as file:  # 만든 사람만 읽는다
            file.write(self._login(user).reveal())
            file.flush()
            yield "--token-file", file.name


@dataclass(frozen=True)
class CommandResult:
    """승인권자의 명령이 끝난 모습. 0이면 받아들여졌고, 1이면 거부됐거나 답을 받지 못했다."""

    returncode: int
    stdout: str
    stderr: str  # 거부됐으면 code와 reason이 있다

    @property
    def answer(self) -> dict[str, Any]:
        """--json으로 받은 승인 창구의 답."""
        assert self.returncode == 0, f"명령이 {self.returncode}로 끝났다: {self.stderr.strip()}"
        return json.loads(self.stdout)


@dataclass(frozen=True)
class ApprovalRecord:
    """승인 창구의 기록 한 줄. contracts/approvals/approval-record.schema.json."""

    time: str
    kind: Literal["attempt", "result"]
    # 요청마다 새 값. attempt와 result를 잇는다. 받아들인 결정이면 신청 줄에도 있다
    decision_id: str
    request_id: str
    action: Literal["approve", "reject"]
    user: str  # 결정하려던 사람
    policy: Policy | None  # attempt에만 있다
    status: str | None  # result에만 있다. unknown이면 답을 받지 못한 것이다
    applied: bool | None  # result에만 있다
    conflict: bool  # 그사이 다른 결정이 끼어들었다
    raw: dict[str, Any] = field(repr=False)


def read_approval_records(text: str) -> list[ApprovalRecord]:
    """승인 창구의 기록 파일을 적힌 순서대로 읽는다. 스키마에 맞지 않는 줄이 있으면 ValueError다.

    attempt는 실행 서비스를 부르기 전에 쓰이므로, 요청이 끝난 뒤에 읽으면 그 요청의 줄이 있다.
    """
    # 줄은 \n으로만 나뉜다. 줄바꿈으로 끝나지 않은 마지막 줄은 쓰는 중인 것이라 읽지 않는다.
    *lines, _ = text.split("\n")
    schema = validator("approvals/approval-record.schema.json")
    records = []
    for number, content in enumerate(lines, 1):
        line = json.loads(content)
        if problem := best_match(schema.iter_errors(line)):
            raise ValueError(f"{number}번째 줄이 승인 기록의 계약과 다르다: {problem.message}")
        judged = line.get("policy")
        policy = (
            Policy(judged["outcome"], judged.get("reason"), judged.get("data_version"))
            if judged is not None
            else None
        )
        records.append(
            ApprovalRecord(
                time=line["time"],
                kind=line["kind"],
                decision_id=line["decision_id"],
                request_id=line["request_id"],
                action=line["action"],
                user=line["user"],
                policy=policy,
                status=line.get("status"),
                applied=line.get("applied"),
                conflict=line.get("conflict", False),
                raw=line,
            )
        )
    return records


def records_of(request_id: str, records: Iterable[ApprovalRecord]) -> list[ApprovalRecord]:
    """신청 번호로 이어지는 승인 창구의 기록. 거부된 시도도 들어 있다."""
    return [record for record in records if record.request_id == request_id]
