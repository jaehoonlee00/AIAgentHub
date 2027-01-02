"""콘솔의 서버가 스스로 내는 오류(contracts/console/openapi.yaml의 Problem)와 고정 화면."""

from collections.abc import Mapping

from starlette.responses import HTMLResponse, JSONResponse

# code: (상태, 제목)
CODES = {
    "invalid_request": (400, "요청의 형식이 틀렸다"),
    "login_required": (401, "로그인이 필요하다. 넘긴 것이 없다"),
    "not_from_console": (403, "콘솔의 페이지가 보낸 요청이 아니다. 넘긴 것이 없다"),
    "page_outdated": (403, "이 페이지를 연 뒤에 다시 로그인했다. 넘긴 것이 없다"),
    "not_found": (404, "그런 경로가 없다"),
    "method_not_allowed": (405, "그 경로에서 쓸 수 없는 메서드다"),
    "internal_error": (500, "서버 안에서 오류가 났다"),
    "identity_unavailable": (503, "Keycloak에 닿지 못했다. 넘긴 것이 없다"),
    "service_unreachable": (503, "서비스에 닿지 못했다. 바뀐 것이 없다"),
    "result_unknown": (504, "넘긴 뒤 답을 받지 못했다. 반영됐을 수 있다"),
}


class Problem(Exception):
    """reason은 로그에만 남긴다(relay.refused). 답에는 싣지 않는다."""

    def __init__(
        self,
        code: str,
        detail: str | None = None,
        *,
        reason: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.reason = reason
        self.headers = headers

    def response(self) -> JSONResponse:
        status, title = CODES[self.code]
        body = {"type": "about:blank", "title": title, "status": status, "code": self.code}
        if self.detail is not None:
            body["detail"] = self.detail
        return JSONResponse(body, status, self.headers, media_type="application/problem+json")


def page(status: int, text: str, href: str, link: str) -> HTMLResponse:
    """실패를 알리는 고정 화면. 요청에서 온 글을 싣지 않는다. CSP 때문에 모양도 없다."""
    return HTMLResponse(
        '<!doctype html><html lang="ko"><head><meta charset="utf-8">'
        f"<title>AIAgentHub 콘솔</title></head><body><p>{text}</p>"
        f'<p><a href="{href}">{link}</a></p></body></html>',
        status,
    )


def login_page(status: int) -> HTMLResponse:
    text = {
        400: "이 로그인은 여기서 시작한 것이 아니거나 시간이 지났습니다.",
        401: "로그인하지 못했습니다.",
        503: "지금은 로그인을 확인할 수 없습니다. 잠시 뒤 다시 해 주세요.",
    }[status]
    return page(status, text, "/login", "다시 로그인하기")


def no_screen() -> HTMLResponse:
    return page(404, "그런 화면이 없습니다.", "/", "처음으로")
