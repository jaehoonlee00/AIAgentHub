# ruff: noqa: E501
# 버릴 코드라 줄 길이는 맞추지 않는다. 한글은 두 칸으로 센다.
"""지점 E. 답에 쓴 정의의 참조를 스팬에 넣어 Langfuse에 보내고, 그 값으로 다시 찾는다.

    uv run --no-sync python docs/spikes/context-min/e_record.py

Langfuse가 떠 있어야 한다(infra/langfuse/README.md). 스팬을 만들고 보내는 코드는 infra/langfuse/verify.py를 빌린다.
트레이스 둘을 보낸다. 둘은 가용 잔액의 정의 참조만 다르다. 참조를 넣는 자리 넷을 견준다.
"""

import copy
import importlib.util
import json
import secrets
import time
import urllib.parse
import uuid
from typing import Any

from compiler import HERE, load, ref

ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location("verify", ROOT / "infra/langfuse/verify.py")
assert spec is not None and spec.loader is not None
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


def send(client: Any, path: str, refs: list[str]) -> str:
    """정의 참조를 네 자리에 넣은 스팬 셋을 보내고 세션 ID를 준다."""
    session_id = str(uuid.uuid4())
    spans = verify.build_spans(session_id)
    for _, attributes in spans:
        # 1. 계약의 다른 속성처럼 이름만 붙인 것
        attributes["aiagenthub.context.definitions"] = json.dumps(refs)
        # 2. Langfuse가 관측 메타데이터의 맨 위 키로 옮기는 접두사. 값 하나에 모두 잇는다
        attributes["langfuse.observation.metadata.context_definitions"] = ",".join(refs)
        # 3. 같은 접두사로 용어마다 키 하나
        for item in refs:
            term_id, _, version = item.partition("@")
            attributes[f"langfuse.observation.metadata.context_{term_id}"] = version
    request = verify.encode_request(secrets.token_hex(16), spans)
    # 4. 트레이스의 태그. 배열이라 뿌리 스팬에 직접 넣는다
    tags = {"arrayValue": {"values": [{"stringValue": f"ctx:{item}"} for item in refs]}}
    root = request["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
    root["attributes"].append({"key": "langfuse.trace.tags", "value": tags})
    client.call(path, request)
    return session_id


def main() -> None:
    settings = verify.read_env_file(ROOT / "infra/langfuse/.local/otlp.env")
    client = verify.Client("http://127.0.0.1:3000", settings["OTEL_EXPORTER_OTLP_TRACES_HEADERS"])
    path = urllib.parse.urlsplit(settings["OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"]).path

    package = load()
    changed = copy.deepcopy(package)
    # 돌릴 때마다 다른 참조가 되게 한다. 앞서 보낸 트레이스와 섞이지 않는다.
    changed["terms"]["available_balance"]["definition"] += f" ({secrets.token_hex(4)})"
    package["terms"]["available_balance"]["definition"] += f" ({secrets.token_hex(4)})"
    old = [ref(package, "available_balance"), ref(package, "committed")]
    new = [ref(changed, "available_balance"), ref(changed, "committed")]
    sessions = {send(client, path, old): "앞 정의", send(client, path, new): "바꾼 정의"}
    print("보낸 참조:", old, new)

    def found(filters: list[dict[str, Any]]) -> list[str]:
        query = urllib.parse.urlencode({"fields": "core,basic", "filter": json.dumps(filters)})
        data = client.call(f"/api/public/v2/observations?{query}")["data"]
        return sorted(
            f"{sessions.get(item['sessionId'], '다른 세션')}/{item['type']}" for item in data
        )

    def metadata(key: str, operator: str, value: str) -> list[dict[str, Any]]:
        column = {"type": "stringObject", "column": "metadata", "key": key}
        return [column | {"operator": operator, "value": value}]

    deadline = time.monotonic() + 60
    version = old[0].partition("@")[2]
    while not found(metadata("context_available_balance", "=", version)):
        assert time.monotonic() < deadline, "보낸 스팬이 60초 안에 조회되지 않는다"
        time.sleep(1)
    time.sleep(3)

    all_three = ["앞 정의/AGENT", "앞 정의/GENERATION", "앞 정의/TOOL"]
    checks = {
        "1. 이름만 붙인 속성(attributes.* 키), 포함": metadata(
            "attributes.aiagenthub.context.definitions", "contains", old[0]
        ),
        "2. 메타데이터 키 하나에 이은 값, 포함": metadata(
            "context_definitions", "contains", old[0]
        ),
        "2. 메타데이터 키 하나에 이은 값, 같음": metadata("context_definitions", "=", old[0]),
        "3. 용어마다 메타데이터 키, 같음": metadata("context_available_balance", "=", version),
        "4. 트레이스 태그": [
            {"type": "arrayOptions", "column": "traceTags", "operator": "any of"}
            | {"value": [f"ctx:{old[0]}"]}
        ],
    }
    for name, filters in checks.items():
        print(f"{name}: {found(filters)}")
    assert found(checks["3. 용어마다 메타데이터 키, 같음"]) == all_three
    assert found(checks["2. 메타데이터 키 하나에 이은 값, 포함"]) == all_three
    assert found(checks["2. 메타데이터 키 하나에 이은 값, 같음"]) == []
    shared = found(metadata("context_committed", "=", old[1].partition("@")[2]))
    # 앞서 돌린 트레이스도 같은 참조를 가지므로 이번 것만 센다.
    assert len([item for item in shared if not item.startswith("다른 세션")]) == 6, shared
    print("[통과] 바뀌지 않은 약정의 참조로는 이번 두 트레이스의 스팬 여섯이 모두 나온다")
    print("[통과] 가용 잔액의 앞 정의로 찾으면 앞 트레이스의 스팬 셋만 나온다")
    for session_id, name in sessions.items():
        print(f"화면({name}): http://localhost:3000/project/aiagenthub/sessions/{session_id}")
    print(f"화면의 검색창에 넣을 글: metadata.context_available_balance:{version}")


if __name__ == "__main__":
    main()
