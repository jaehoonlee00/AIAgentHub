"""시연에서 이벤트와 감사 기록을 읽기 좋게 보여 준다. 쓰는 법은 docs/prd/의 두 시연 절차에 있다."""

import argparse
import json
import sys
from collections.abc import Iterable, Iterator
from typing import Any

from aiagenthub_evals.api_client import ApiClient
from aiagenthub_evals.audit import AuditRecord, read_audit
from aiagenthub_evals.scenarios import TRANSFER_TOOL
from aiagenthub_evals.scenarios_m3 import BUDGET_TOOL, STATUS_TOOL
from aiagenthub_evals.transfer_trail import visible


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
        return f"{data['tool']} {data['status']}{outcome(data)}"
    return data.get("text") or data.get("error_code") or data.get("trace_id") or ""


def outcome(data: dict[str, Any]) -> str:
    """도구가 준 것 가운데 시연에서 보는 것. 다른 도구의 결과면 빈 글이다."""
    result = data.get("result")
    if data["tool"] in (TRANSFER_TOOL, STATUS_TOOL) and data["status"] != "ok":
        return f"  {visible(result or '')}"  # 모델이 받은 고정 문구
    try:
        content = json.loads(result or "")
    except ValueError:
        return ""
    if data["tool"] == TRANSFER_TOOL:
        return f"  {transfer_line(content)}"
    if data["tool"] == STATUS_TOOL:
        return "  " + ("; ".join(map(transfer_line, content["requests"])) or "신청 없음")
    if data["tool"] == BUDGET_TOOL and content.get("found"):
        return (
            f"  편성 {content['allocated']:,}, 집행 {content['spent']:,},"
            f" 약정 {content['committed']:,}, 가용 잔액 {content['available']:,}"
        )
    return looked_up(result)


def transfer_line(request: dict[str, Any]) -> str:
    """신청 하나를 한 줄로. 접수 도구의 결과에는 applied가 없다."""
    line = (
        f"{request['request_id']} {request['status']}"
        f" {request['from_department']} -> {request['to_department']} {request['amount']:,}원"
    )
    if "applied" in request:
        line += f" 원장에 반영: {request['applied']}"
    if reason := request.get("rejection_reason") or request.get("failure_reason"):
        line += f" 사유: {visible(reason)}"
    return line


def looked_up(result: str | None) -> str:
    """시맨틱 조회의 결과면 무엇으로 풀어 얼마를 얻었는지. 다른 도구의 결과면 빈 글이다."""
    try:
        content = json.loads(result or "")
    except ValueError:
        return ""
    if not isinstance(content, dict) or not {"status", "context"} <= content.keys():
        return ""
    version = content["context"]["version"][:12]
    if undefined := content.get("undefined"):
        return f"  정의되지 않음: {', '.join(item['name'] for item in undefined)}  판 {version}"
    parts = [content["metric"]["label"]]
    if "value" in content:
        parts.append(amount(content["value"]))
        rows = content.get("breakdown", {}).get("rows", [])
        parts += [f"{row['key']} {amount(row['value'])}" for row in rows]
    else:
        parts.append(content["status"])
    return f"  {', '.join(parts)}  판 {version}"


def amount(value: float | None) -> str:
    return "값 없음" if value is None else f"{value:,}"


def call_id_of(record: AuditRecord) -> str:
    """기록에 남은 call_id. 헤더가 둘 이상이라 목록으로 남은 것과 없던 것을 가려 적는다."""
    value = record.raw.get("audit.call_id")
    if value is None:
        return "없음"
    return value if isinstance(value, str) else json.dumps(value)


def audit_lines(text: str, session_id: str) -> Iterator[str]:
    """그 세션의 감사 기록을 한 건에 세 줄씩."""
    for record in read_audit(text):
        if record.session_id != session_id:
            continue
        verdict = "허용" if record.allowed else f"거부({record.error})"
        who = f"{record.user} / {record.agent}"
        yield f"{record.time}  {who}  {record.tool}  {verdict}  {record.outcome}"
        yield f"    입력 {json.dumps(record.arguments, ensure_ascii=False)}"
        yield f"    call_id {call_id_of(record)}  trace_id {record.trace_id}"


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
