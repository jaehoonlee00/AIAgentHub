"""오류 응답(contracts/common.md의 "오류 형식"과 "M3에서 더하는 것"의 오류 코드)."""

from collections.abc import Mapping

from fastapi.responses import JSONResponse

# code: (상태, 제목)
CODES = {
    "invalid_request": (400, "요청의 형식이 틀렸다"),
    "missing_identity": (401, "사용자 신원이 없거나 형식이 틀렸다"),
    "invalid_token": (401, "로그인 토큰을 받을 수 없다"),
    "not_permitted": (403, "정책이 거부했다"),
    "not_found": (404, "그런 경로가 없다"),
    "request_not_found": (404, "그런 신청이 없다"),
    "method_not_allowed": (405, "그 경로에서 쓸 수 없는 메서드다"),
    "already_decided": (409, "이미 반대로 끝난 신청이다"),
    "internal_error": (500, "서버 안에서 오류가 났다"),
    "identity_unavailable": (503, "로그인 토큰을 확인하지 못했다. 바뀐 것이 없다"),
    "policy_unavailable": (503, "정책의 판정을 받지 못했다. 바뀐 것이 없다"),
    "record_failed": (503, "승인 창구의 기록을 쓰지 못했다. 바뀐 것이 없다"),
    "ledger_unavailable": (503, "실행 서비스나 DB에 닿지 못했다. 바뀐 것이 없다"),
    "credentials_unavailable": (
        503,
        "실행 서비스가 DB의 자격증명을 받지 못했다. 바뀐 것이 없다",
    ),
    "execution_unknown": (
        503,
        "실행 서비스의 답을 받지 못했다. 반영됐을 수 있다. 신청을 다시 읽으면 안다",
    ),
}


class Problem(Exception):
    def __init__(self, code: str, detail: str | None = None, reason: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.reason = reason  # not_permitted일 때만. 정책이 낸 사유다

    def response(self, headers: Mapping[str, str] | None = None) -> JSONResponse:
        status, title = CODES[self.code]
        body = {"type": "about:blank", "title": title, "status": status, "code": self.code}
        if self.detail is not None:
            body["detail"] = self.detail
        if self.reason is not None:
            body["reason"] = self.reason
        if self.code == "invalid_token":
            headers = {**(headers or {}), "WWW-Authenticate": "Bearer"}
        return JSONResponse(body, status, headers, media_type="application/problem+json")
