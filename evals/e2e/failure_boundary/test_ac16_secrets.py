"""AC-16: 모델 키, 도구 토큰, 서명 키와 그 밖의 비밀은 남는 기록 어디에도 없다."""

import json

from aiagenthub_evals.fake_model import SALES_1, call
from aiagenthub_evals.logs import find_secrets
from aiagenthub_evals.tokens import make_token, token_header

# 비밀이 아닌 글을 질문과 도구 입력에 심는다. 기록에 실제로 남는 글을 찾아내는지 본다.
PLANTED = "planted-marker-7f3a9c51"
# 로그를 남기지 않는 시험용 컨테이너. 다른 서비스의 로그가 비어 있으면 find_secrets가 오류를 낸다.
SILENT = {"fake-model", "fake-model-2", "fake-otlp", "boundary-client"}

LOCAL_SECRETS = {
    "POSTGRES_PASSWORD",
    "RUNTIME_DB_PASSWORD",
    "LEDGER_READER_DB_PASSWORD",
    "SESSION_KEY",
}


def test_ac16_secrets_are_nowhere(stack) -> None:
    api = stack.api()
    stack.model.script([[call("get_budget_status", {**SALES_1, "department": PLANTED})]])
    planted = api.start(f"{PLANTED}의 예산을 알려 줘.")
    assert api.wait(planted)["status"] == "completed"

    # 첫 질문. 원장까지 다녀오는 기본 각본이다.
    before = stack.model.requests()
    stack.model.reset()
    answered = api.start("영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘.")
    assert api.wait(answered)["status"] == "completed"
    stack.audit(answered, at_least=3)

    # 모델이 받은 키를 오류 글에 되돌려주는 인증 실패
    stack.model.script(error_status=401)
    refused = api.start("영업2팀은 얼마나 남았어?")
    session = api.wait(refused)
    assert (session["status"], session["runs"][0]["error_code"]) == ("failed", "model_auth_failed")

    requests = before + stack.model.requests()
    assert {request["status"] for request in requests} == {200, 401}
    assert {request["authorization"] for request in requests} == {f"Bearer {stack.model_key}"}

    sources: dict[str, str | bytes] = {
        "트레이스": stack.otlp.raw(),
        "감사 기록": stack.audit_text(),
        "DB": stack.database_dump(),
        "모델 요청 본문": json.dumps([r["body"] for r in requests], ensure_ascii=False),
        "모델 요청의 주소와 헤더": json.dumps(
            [
                [
                    r["path"],
                    r["query"],
                    {k: v for k, v in r["headers"].items() if k != "authorization"},
                ]
                for r in requests
            ]
        ),
    }
    assert SILENT <= set(stack.services())
    for service in stack.services():
        log = stack.logs(service)
        if service not in SILENT or log.strip():
            sources[f"{service} 로그"] = log
    # 이 시험의 실행이 들어 있는 기록을 뒤지고 있다.
    for session_id in (planted, answered, refused):
        for name in ("트레이스", "DB", "runtime 로그"):
            assert find_secrets({"세션": session_id}, {name: sources[name]}), name

    # 오류 글이 섞이기 가장 쉬운, 실패한 모델 호출의 스팬도 들어 있다.
    failed = [span for span in stack.otlp.spans(refused) if span["status"] == "ERROR"]
    assert "chat" in {span["attributes"]["gen_ai.operation.name"] for span in failed}

    # DB 비밀번호와 게이트웨이의 세션 키. 같은 파일의 짧은 값은 비밀이 아니다.
    made = (stack.private_key_file.parents[1] / "secrets.env").read_text(encoding="utf-8")
    settings = dict(line.split("=", 1) for line in made.splitlines() if "=" in line)
    local = {name: value for name, value in settings.items() if name in LOCAL_SECRETS}
    assert set(local) == LOCAL_SECRETS
    secrets = {
        **local,
        "모델 키": stack.model_key,
        "도구 토큰": token_header(),
        "서명 키": stack.private_key_file.read_text(encoding="ascii"),
    }
    assert find_secrets(secrets, sources) == []

    # 찾는 함수가 듣는지. 질문과 입력에 심은 글은 내용을 남기는 곳에서만 나온다.
    assert set(find_secrets({"심은 글": PLANTED}, sources)) == {
        f"심은 글: {name}"
        for name in ("트레이스", "감사 기록", "DB", "모델 요청 본문", "gateway 로그")
    }
    # DB에서는 16진수로 적힌 체크포인트 안의 것도 찾는다.
    assert PLANTED.encode().hex() in str(sources["DB"])
    # 찾는 값마다, 어느 출처에 섞여 있어도 찾는다.
    # 실행 중에 쓰인 토큰의 값은 모르므로 새로 만든 토큰으로 본다.
    leaked = {**secrets, "도구 토큰": make_token()}
    for source, content in sources.items():
        data = content.encode() if isinstance(content, str) else content
        for name, value in leaked.items():
            mixed = {source: data + json.dumps({"x": value}).encode()}
            assert find_secrets({name: secrets[name]}, mixed) == [f"{name}: {source}"]
