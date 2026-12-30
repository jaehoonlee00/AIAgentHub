"""Langfuse에 남은 트레이스에서 답의 근거를 찾는다. 쓰는 법은 docs/prd/m2-demo.md에 있다.

    python -m evals.demo.trace session <세션 ID>                  # 그 세션이 쓴 판과 정의
    python -m evals.demo.trace find finance-budget@<판 64자>      # 그 판을 쓴 세션
    python -m evals.demo.trace find term.balance@<해시 12자>      # 그 정의를 쓴 세션

make up-langfuse로 띄운 Langfuse의 API를 루프백으로 부른다. 찾는 키는
contracts/telemetry/README.md의 "Langfuse에서 찾기"에 있다. 화면의 검색창에 넣을 글도 찍는다.
"""

import argparse
import json
import os
import sys
import urllib.parse
from collections import Counter
from typing import Any

from infra.langfuse.verify import DEFAULT_DIR, Client, read_env_file

FIELDS = "core,basic,metadata"
PACKAGE = "finance-budget"
PAGE = 1000  # API가 한 번에 주는 가장 많은 수


def search_key(reference: str) -> tuple[str, str]:
    """`패키지@판`이나 `정의의 id@해시`를 메타데이터의 키와 값으로 바꾼다."""
    name, _, value = reference.partition("@")
    if not value:
        raise SystemExit("finance-budget@<판>이나 <정의의 id>@<해시>로 적는다")
    if name == PACKAGE:
        return "context_version", value
    return f"context_def_{name.replace('.', '_')}", value


def observations(client: Client, **query: str) -> list[dict[str, Any]]:
    text = urllib.parse.urlencode({"fields": FIELDS, "limit": PAGE} | query)
    found = client.call(f"/api/public/v2/observations?{text}")["data"]
    if len(found) == PAGE:
        print(f"{PAGE}개까지만 읽었다. 더 있을 수 있다", file=sys.stderr)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("session").add_argument("session_id")
    commands.add_parser("find").add_argument("reference")
    options = parser.parse_args()

    headers = read_env_file(DEFAULT_DIR / "otlp.env")["OTEL_EXPORTER_OTLP_TRACES_HEADERS"]
    client = Client(f"http://127.0.0.1:{os.environ.get('LANGFUSE_PORT') or '3000'}", headers)

    if options.command == "session":
        spans = observations(client, sessionId=options.session_id)
        for span in sorted(spans, key=lambda span: span["startTime"]):
            metadata = span.get("metadata") or {}
            print(f"{span['type']:<11}{span['name']}")
            print(f"    판 {metadata.get('context_version', '없음')}")
            if used := metadata.get("context_definitions"):
                print(f"    정의 {used}")
        return 0 if spans else 1

    key, value = search_key(options.reference)
    print(f"화면의 검색창: metadata.{key}:{value}")
    column = {"type": "stringObject", "column": "metadata", "key": key}
    condition = [column | {"operator": "=", "value": value}]
    found = observations(client, filter=json.dumps(condition))
    for session_id, count in Counter(span["sessionId"] for span in found).items():
        print(f"세션 {session_id}  스팬 {count}개")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
