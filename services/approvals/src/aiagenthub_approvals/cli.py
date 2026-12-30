"""승인권자의 명령. 승인 창구의 API를 불러 목록을 보고, 승인하거나 거절한다.

    python -m aiagenthub_approvals.cli --user lead-park list

승인 창구가 준 값만 보여 준다. 누가 무엇을 볼 수 있는지는 승인 창구가 정책에 물어 정한다.
"""

import argparse
import json
import sys
from typing import Any

import httpx2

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


def identity_headers(user: str) -> dict[str, str]:
    """단계 1의 시험용 신원. 단계 2에서는 이 자리만 로그인 토큰으로 바꾼다."""
    return {"X-User-Id": user}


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="aiagenthub_approvals.cli", description="승인 창구의 신청을 보고 결정한다"
    )
    parser.add_argument("--url", default=DEFAULT_URL, help=f"승인 창구의 주소. 기본 {DEFAULT_URL}")
    parser.add_argument("--user", required=True, help="결정하는 사람(단계 1의 시험용 신원)")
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
                headers=identity_headers(args.user),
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
        print(json.dumps(answer, ensure_ascii=False))
    elif args.command == "list":
        requests = answer["requests"]
        print("\n\n".join(map(describe, requests)) if requests else "신청이 없다.")
    else:
        print(describe(answer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
