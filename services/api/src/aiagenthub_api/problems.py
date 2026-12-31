"""오류 응답(contracts/common.md의 "오류 형식")."""

from collections.abc import Mapping

from fastapi.responses import JSONResponse

# code: (상태, 제목)
CODES = {
    "invalid_request": (400, "요청의 형식이 틀렸다"),
    "missing_identity": (401, "사용자 신원이 없거나 형식이 틀렸다"),
    "invalid_token": (401, "로그인 토큰이 없거나 확인에 실패했다"),
    "not_session_owner": (403, "세션을 만든 사람만 할 수 있다"),
    "not_found": (404, "그런 경로가 없다"),
    "method_not_allowed": (405, "그 경로에서 쓸 수 없는 메서드다"),
    "session_not_found": (404, "그런 세션이 없다"),
    "agent_not_found": (404, "그런 에이전트 정의가 없다"),
    "run_in_progress": (409, "이미 도는 실행이 있다"),
    "resume_required": (409, "중단되거나 실패한 세션이다. 먼저 재개한다"),
    "nothing_to_resume": (409, "완료된 세션이라 재개할 것이 없다"),
    "internal_error": (500, "서버 안에서 오류가 났다"),
    "identity_unavailable": (503, "지금은 로그인 토큰을 확인할 수 없다"),
}


class Problem(Exception):
    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail

    def response(self, headers: Mapping[str, str] | None = None) -> JSONResponse:
        status, title = CODES[self.code]
        body = {"type": "about:blank", "title": title, "status": status, "code": self.code}
        if self.detail is not None:
            body["detail"] = self.detail
        if self.code == "invalid_token":
            headers = {**(headers or {}), "WWW-Authenticate": "Bearer"}
        return JSONResponse(body, status, headers, media_type="application/problem+json")
