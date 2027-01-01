"""승인권자의 명령. 승인 창구의 API를 불러 목록을 보고, 승인하거나 거절한다.

    python -m aiagenthub_approvals.cli --token-file ~/desk.token list
    python -m aiagenthub_approvals.cli --user lead-park list    (단계 1의 시험용 신원)

승인 창구가 준 값만 보여 준다. 누가 무엇을 볼 수 있는지는 승인 창구가 정책에 물어 정한다.
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, NoReturn

import httpx2

from .ledger import REQUEST_ID
from .text import escape_invisible

DEFAULT_URL = "http://127.0.0.1:8010"
# 승인 창구는 실행 서비스를 15초 기다린다. 부르는 쪽은 그보다 길게 기다린다(contracts/common.md).
TIMEOUT_SECONDS = 25.0
STATUSES = {
    "pending": "승인 대기",
    "approved": "승인됐고 실행을 기다린다",
    "rejected": "거절됨",
    "executed": "실행됨",
    "failed": "실행 실패",
}
FAILURES = {"insufficient_balance": "보내는 칸의 잔액 부족"}


# HTTP의 Bearer 토큰에 쓸 수 있는 글자(RFC 6750). 다른 파일을 잘못 준 것을 보내지 않는다.
_TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*")


def identity_headers(user: str | None, token_file: Path | None) -> dict[str, str]:
    """요청에 싣는 신원. 토큰의 내용은 읽지 않는다. 보낼 수 없는 파일이면 ValueError다."""
    if token_file is None:
        return {"X-User-Id": user or ""}
    try:
        token = token_file.read_text(encoding="ascii").strip()
    except (OSError, ValueError):
        # 예외의 글에 파일의 내용이 실릴 수 있다. 옮기지 않는다.
        raise ValueError("토큰 파일을 읽을 수 없다") from None
    if not _TOKEN.fullmatch(token):
        raise ValueError("토큰 파일의 글이 토큰 하나가 아니다")
    return {"Authorization": f"Bearer {token}"}


def describe(request: dict[str, Any]) -> str:
    """신청 하나를 사람이 읽는 글로. PRD 4.5절의 항목이 모두 나온다."""

    def shown(key: str) -> str:
        # 저장된 사유에는 방향 제어 글자가 있을 수 있다. 화면을 바꾸지 못하게 풀어 적는다.
        return escape_invisible(str(request[key]))

    status = shown("status")
    cell = f"{shown('expense_item')} / {shown('quarter')}"
    lines = [
        f"{shown('request_id')}  {STATUSES.get(status, status)}",
        f"  신청한 사람        {shown('requested_by')}",
        f"  에이전트           {shown('agent')}",
        f"  세션               {shown('session_id')}",
        f"  보내는 칸          {shown('from_department')} / {cell}",
        f"  받는 칸            {shown('to_department')} / {cell}",
        f"  금액               {request['amount']:,}원",
        f"  접수 때 가용 잔액  {request['available_at_intake']:,}원",
        f"  계약의 판          {shown('contract_package')} {shown('contract_version')}",
        f"  접수한 때          {shown('requested_at')}",
    ]
    if request["decided_by"] is not None:
        lines.append(f"  결정한 사람        {shown('decided_by')} ({shown('decided_at')})")
    if request["rejection_reason"] is not None:
        lines.append(f"  거절 사유          {shown('rejection_reason')}")
    if request["failure_reason"] is not None:
        failure = shown("failure_reason")
        lines.append(f"  실패 사유          {FAILURES.get(failure, failure)}")
    if request["status"] != "pending":
        lines.append(f"  원장에 반영        {'됐다' if request['applied'] else '안 됐다'}")
    return "\n".join(lines)


class _Parser(argparse.ArgumentParser):
    """argparse의 오류의 글은 틀린 인자를 되풀이한다. 거기에 토큰이 있을 수 있어 옮기지 않는다.

    하위 명령의 파서도 이 종류로 만들어진다.
    """

    def error(self, message: str) -> NoReturn:
        self.refuse("인자가 틀렸다. 쓰는 법은 --help로 본다")

    def refuse(self, text: str) -> NoReturn:
        """받은 값이 들지 않은 글로 끝낸다."""
        super().error(text)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(
        prog="aiagenthub_approvals.cli",
        description="승인 창구의 신청을 보고 결정한다",
        # 줄인 이름(--token)으로 토큰을 인자에 적는 일이 없게 한다.
        allow_abbrev=False,
    )
    parser.add_argument("--url", default=DEFAULT_URL, help=f"승인 창구의 주소. 기본 {DEFAULT_URL}")
    who = parser.add_mutually_exclusive_group(required=True)
    who.add_argument("--token-file", type=Path, help="로그인 토큰이 든 파일(단계 2)")
    who.add_argument("--user", help="결정하는 사람(단계 1의 시험용 신원)")
    parser.add_argument("--json", action="store_true", help="승인 창구의 답을 JSON 그대로 낸다")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="내가 결정할 수 있는 신청의 목록")
    listing.add_argument("--status", default="pending", choices=sorted(STATUSES))
    for name, text in (("show", "신청 하나"), ("approve", "승인한다"), ("reject", "거절한다")):
        command = commands.add_parser(name, help=text)
        command.add_argument("request_id")
        if name == "reject":
            command.add_argument("--reason", required=True, help="거절 사유. 200자까지의 한 줄")
    args = parser.parse_args(argv)
    try:
        headers = identity_headers(args.user, args.token_file)
    except ValueError as error:
        parser.refuse(str(error))
    # 경로에 붙는 값이다. 형식이 다른 글로 다른 경로를 부르지 않는다.
    if args.command != "list" and not REQUEST_ID.fullmatch(args.request_id):
        parser.refuse("신청 번호의 형식이 아니다(예: TRQ-7K2M9QXA)")

    path = "/v1/transfer-requests"
    method, params, body = "GET", None, None
    if args.command == "list":
        params = {"status": args.status}
    else:
        path += f"/{args.request_id}"
    if args.command in ("approve", "reject"):
        method, path = "POST", f"{path}/{args.command}"
    if args.command == "reject":
        body = {"reason": args.reason}
    try:
        with httpx2.Client(trust_env=False, timeout=TIMEOUT_SECONDS) as http:
            response = http.request(
                method,
                args.url.rstrip("/") + path,
                params=params,
                json=body,
                headers=headers,
            )
        answer = response.json()
    except (httpx2.HTTPError, ValueError):
        print(
            "승인 창구의 답을 받지 못했다. 결정을 보냈다면 신청을 다시 읽어 확인한다.",
            file=sys.stderr,
        )
        return 1
    if response.status_code != 200 or not isinstance(answer, dict):
        problem = answer if isinstance(answer, dict) else {}
        parts = [str(problem.get(key)) for key in ("code", "reason", "title", "detail")]
        shown = " ".join(part for part in parts if part != "None")
        print(escape_invisible(f"거부됐다({response.status_code}): {shown}"), file=sys.stderr)
        return 1
    if args.json:
        # 저장된 사유의 방향 제어 글자가 화면을 바꾸지 못하게 ASCII로 적는다. 값은 받은 것과 같다.
        print(json.dumps(answer, ensure_ascii=True))
    elif args.command == "list":
        requests = answer["requests"]
        print("\n\n".join(map(describe, requests)) if requests else "신청이 없다.")
    else:
        print(describe(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
