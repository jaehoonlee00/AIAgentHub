"""진입 API(contracts/api/openapi.yaml)의 클라이언트."""

import json
import time
from collections.abc import Callable, Iterator, Mapping
from typing import Any

import httpx

from aiagenthub_evals.secret import Secret, bearer, reveal


class ApiError(Exception):
    """problem+json으로 온 오류."""

    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"{status} {code}")
        self.status = status
        self.code = code


class ApiClient:
    """사용자 한 명의 클라이언트. 재개를 운영자가 하는 것처럼 사용자가 다르면 하나 더 만든다.

    login을 주면 그 사람의 로그인 토큰으로, 주지 않으면 이름(X-User-Id)으로 부른다. user가 None이면
    신원을 싣지 않는다. headers는 모든 요청에 더 싣는다. 틀린 토큰이나 남의 이름을 실을 때 쓴다.
    """

    def __init__(
        self,
        base_url: str,
        user: str | None,
        login: Callable[[str], Secret] | None = None,
        headers: Mapping[str, str | Secret] | None = None,
    ) -> None:
        self._user, self._login, self._extra = user, login, dict(headers or {})
        # 이벤트가 없어도 15초마다 keep-alive가 온다.
        self._http = httpx.Client(base_url=base_url, trust_env=False, timeout=30)

    def start(self, message: str, agent_id: str | None = None) -> str:
        """세션을 만들고 첫 질문을 보낸다. 세션 ID를 돌려준다."""
        body = {"message": message}
        if agent_id is not None:
            body["agent_id"] = agent_id
        return self._send("POST", "/v1/sessions", body)["session_id"]

    def send(self, session_id: str, message: str) -> str:
        """후속 질문을 보낸다. 실행 ID를 돌려준다."""
        return self._send("POST", f"/v1/sessions/{session_id}/messages", {"message": message})[
            "run_id"
        ]

    def resume(self, session_id: str) -> str:
        """중단된 세션을 재개한다. 실행 ID를 돌려준다."""
        return self._send("POST", f"/v1/sessions/{session_id}/resume")["run_id"]

    def sessions(self) -> dict[str, Any]:
        """대화의 목록. own은 이 사람의 것, others는 운영자에게만 있는 남의 중단된 것이다."""
        return self._send("GET", "/v1/sessions")

    def session(self, session_id: str) -> dict[str, Any]:
        return self._send("GET", f"/v1/sessions/{session_id}")

    def wait(self, session_id: str, seconds: float = 60) -> dict[str, Any]:
        """도는 실행이 끝날 때까지 기다려 세션을 돌려준다. 어떻게 끝났는지는 부르는 쪽이 본다."""
        deadline = time.monotonic() + seconds
        while (session := self.session(session_id))["status"] == "running":
            if time.monotonic() > deadline:
                raise TimeoutError(f"{seconds}초 안에 실행이 끝나지 않았다")
            time.sleep(0.1)
        return session

    def events(self, session_id: str, after: int = 0) -> Iterator[dict[str, Any]]:
        """seq가 after보다 뒤인 이벤트. 도는 실행이 있으면 끝날 때까지 오는 대로 준다."""
        headers = self._headers() | {"Last-Event-ID": str(after)}
        with self._http.stream(
            "GET", f"/v1/sessions/{session_id}/events", headers=headers
        ) as response:
            if response.is_error:
                response.read()
            self._check(response)
            # iter_lines()는 U+2028에서도 줄을 나눈다. 진입 API가 그 글자를 바꿔 보내므로 괜찮다.
            for line in response.iter_lines():
                if line.startswith("data:"):
                    yield json.loads(line.removeprefix("data:"))

    def _headers(self) -> dict[str, str]:
        """보내기 직전에 만든다. 로그인 토큰은 5분만 살아 요청마다 다를 수 있다."""
        identity: dict[str, str | Secret] = {}
        if self._user is not None:
            identity = (
                {"X-User-Id": self._user}
                if self._login is None
                else {"Authorization": bearer(self._login(self._user))}
            )
        return {name: reveal(value) for name, value in (identity | self._extra).items()}

    def _send(self, method: str, path: str, body: dict[str, str] | None = None) -> dict[str, Any]:
        response = self._http.request(method, path, json=body, headers=self._headers())
        self._check(response)
        return response.json()

    @staticmethod
    def _check(response: httpx.Response) -> None:
        if response.headers.get("content-type", "").startswith("application/problem+json"):
            raise ApiError(response.status_code, response.json()["code"])
        response.raise_for_status()
