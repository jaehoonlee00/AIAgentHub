"""시연에서 이벤트와 감사 기록을 읽기 좋게 보여 준다. 쓰는 법은 docs/prd/m1-demo.md에 있다."""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator
from typing import Any

from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.audit import read_audit


def event_lines(events: Iterable[dict[str, Any]], until_tool: str | None = None) -> Iterator[str]:
    """이벤트를 오는 대로 한 줄씩. until_tool이 시작되면 거기서 멈춘다."""
    for event in events:
        yield f"{event['seq']:>3}  {event['at'][11:23]}  {event['type']:<18}{detail(event)}"
        if event["type"] == "tool.started" and event["data"]["tool"] == until_tool:
            return


def detail(event: dict[str, Any]) -> str:
    data = event["data"]
    if event["type"] == "tool.started":
        return f"{data['tool']} {json.dumps(data['arguments'], ensure_ascii=False)}"
    if event["type"] == "tool.completed":
        return f"{data['tool']} {data['status']}"
    return data.get("text") or data.get("error_code") or data.get("trace_id") or ""


def audit_lines(text: str, session_id: str) -> Iterator[str]:
    """그 세션의 감사 기록을 한 건에 세 줄씩."""
    for record in read_audit(text):
        if record.session_id != session_id:
            continue
        verdict = "허용" if record.allowed else f"거부({record.error})"
        who = f"{record.user} / {record.agent}"
        yield f"{record.time}  {who}  {record.tool}  {verdict}  {record.outcome}"
        yield f"    입력 {json.dumps(record.arguments, ensure_ascii=False)}"
        yield f"    call_id {record.call_id}  trace_id {record.trace_id}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    events = commands.add_parser("events", help="세션의 이벤트. 도는 실행이 있으면 끝까지 따라간다")
    events.add_argument("session_id")
    events.add_argument("--after", type=int, default=0, help="이 번호보다 뒤의 것만")
    events.add_argument("--until-tool", help="이 도구의 호출이 시작되면 멈춘다")
    events.add_argument("--api-url", default="http://127.0.0.1:8000")
    audit = commands.add_parser("audit", help="표준 입력으로 받은 감사 기록에서 세션의 것만")
    audit.add_argument("session_id")
    options = parser.parse_args()

    if options.command == "events":
        api = ApiClient(options.api_url, "ops-01")
        shown = event_lines(api.events(options.session_id, options.after), options.until_tool)
    else:
        shown = audit_lines(sys.stdin.read(), options.session_id)
    empty = True
    for line in shown:
        print(line, flush=True)
        empty = False
    if empty:
        print("보여 줄 것이 없다", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
