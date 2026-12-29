# 평가와 종단 시험

전체를 이어 붙였을 때 `docs/prd/prd-v0.md` 5절의 수용 기준이 채워지는지 확인하는 곳이다. 모듈 하나의 시험은 그 모듈에 있다.

## 수용 기준과 시험 파일

파일은 "작업" 열의 작업이 만든다. 자동 기준은 가짜 모델로 `make e2e`에서 돌고, 실모델 기준은 T-020이 만든 명령을 T-022가 실제 모델로 돌린다.

| 기준 | 확인 | 파일 | 작업 | 주로 쓰는 도구 |
|---|---|---|---|---|
| AC-01 | 자동 | `evals/e2e/main_path/test_ac01_session.py` | T-018 | `ApiClient` |
| AC-02 | 자동 | `evals/e2e/main_path/test_ac02_definition.py` | T-018 | `FakeModel.requests` |
| AC-03 | 자동 | `evals/e2e/main_path/test_ac03_loop.py` | T-018 | `FakeModel`, `count_tool_received` |
| AC-04 | 자동 | `evals/e2e/main_path/test_ac04_model_swap.py` | T-018 | `FakeModel` 둘 |
| AC-05 | 실모델 | `evals/real_model/` | T-020 | `ApiClient` |
| AC-06 | 자동 | `evals/e2e/main_path/test_ac06_identity.py` | T-018 | `FakeModel.script`, `read_audit`, `count_tool_received` |
| AC-07 | 자동 | `evals/e2e/failure_boundary/test_ac07_gateway_down.py` | T-019 | `ApiClient.events`, `FakeOtlp`, `count_tool_received` |
| AC-08 | 자동 | `evals/e2e/failure_boundary/test_ac08_denied_tool.py` | T-019 | `FakeModel.script`, `make_token`, `read_audit`, `expense-tester` |
| AC-09 | 자동 | `evals/e2e/failure_boundary/test_ac09_resume.py` | T-019 | `ApiClient.events`, `read_audit`, `count_tool_received` |
| AC-10 | 자동 | `evals/e2e/main_path/test_ac10_follow_up.py` | T-018 | `FakeModel.requests` |
| AC-11 | 실모델 | `evals/real_model/` | T-020 | `ApiClient` |
| AC-12 | 자동 | `evals/e2e/failure_boundary/test_ac12_trace.py` | T-019 | `FakeOtlp.spans`, `span_problems` |
| AC-13 | 자동 | `evals/e2e/failure_boundary/test_ac13_trace_to_audit.py` | T-019 | `FakeOtlp.spans`, `read_audit` |
| AC-14 | 실모델 | `evals/real_model/` | T-020 | `ApiClient` |
| AC-15 | 자동 | `evals/e2e/failure_boundary/test_ac15_boundary.py` | T-019 | `make_token`, `read_audit`, `count_tool_received` |
| AC-16 | 자동 | `evals/e2e/failure_boundary/test_ac16_secrets.py` | T-019 | `FakeModel.script(error_status=401)`, `FakeOtlp.raw`와 `rejected`, `token_header`, `find_secrets` |

시연에만 쓰는 것(가짜 모델을 띄우는 구성, 도구 지연, 이벤트와 감사 기록 보기)은 `evals/demo/`에 있다. 쓰는 법은 `docs/prd/m1-demo.md`에 있다.

## 도구

패키지 `aiagenthub_evals`(`evals/src/`)에 있다. 이 도구의 시험은 `evals/tests/`에 있고 `make check`에서 돈다.

| 모듈 | 내용 |
|---|---|
| `fake_model` | 가짜 모델 서버와, 시험에서 이를 다루는 `FakeModel` |
| `fake_otlp` | 가짜 OTLP/HTTP 서버, 이를 다루는 `FakeOtlp`, 스팬을 계약에 비추어 보는 `span_problems` |
| `serving` | `running(app)`은 시험 안에서 가짜 서버를 빈 포트에 띄운다 |
| `api_client` | 진입 API의 `ApiClient`. 사용자마다 하나씩 만든다 |
| `tokens` | `make_token`. 시험 키로 도구 토큰을 만든다. `omit`으로 클레임을 뺀다. `token_header`는 실행 중에 쓰인 토큰을 찾을 때 쓴다 |
| `audit` | `read_audit`. 감사 기록을 `contracts/gateway/README.md`의 표대로 읽는다 |
| `logs` | `count_tool_received`는 MCP 서버가 받은 호출을 세고, `find_secrets`는 비밀 문자열을 찾는다 |

시험용 에이전트 `expense-tester`의 정의는 `evals/agent-defs/`에 있다. 운영 구성에는 싣지 않는다.

### 컨테이너에서 띄우기

```
python -m aiagenthub_evals.fake_model --host 0.0.0.0   # 9201, MODEL_BASE_URL=http://<이름>:9201/v1
python -m aiagenthub_evals.fake_otlp --host 0.0.0.0    # 9202, OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://<이름>:9202/v1/traces
```

- 포트는 `--port`로 바꾼다. 두 서버는 저장소의 파일을 읽지 않으므로 패키지만 설치돼 있으면 된다.
- `/_test/`로 시작하는 경로로 시험이 각본을 바꾸고 받은 것을 읽는다. 인증이 없고 받은 키를 그대로 보여 주므로 시험 구성에서만, 호스트에는 루프백으로만 연다.
- 받은 것은 메모리에만 있다. 컨테이너를 다시 띄우면 사라지고 각본도 처음으로 돌아간다.

### 가짜 모델의 각본

- 손대지 않으면 PRD 4.1절의 대화를 그대로 한다. 첫 질문에 조회 도구 셋을 하나씩 부르고 답하고, 둘째 질문부터는 영업2팀의 예산 현황을 조회하고 답한다. 답은 정해 둔 글이다. 도구 결과가 맞는지는 이 답이 아니라 이벤트의 도구 결과로 확인한다.
- `FakeModel.script([[call("get_budget_status", {...})], ...], "답")`으로 바꾼다. 안쪽 목록이 모델 응답 하나이고, 여럿을 넣으면 한꺼번에 부른다. 질문마다 다르게 하려면 `write_script`를 쓴다.
- 다음 응답은 받은 대화에 있는 도구 호출의 단계로만 고른다. 재개해서 같은 대화가 다시 오면 같은 응답을 준다.
- 도구 호출의 결과가 빠진 대화에는 진짜 엔드포인트처럼 400을 낸다.
- `script(error_status=401)`이면 모든 요청에 401을 내고 받은 키를 오류 글에 되돌려준다.

### 읽을 때 조심할 것

- 감사 기록은 응답이 끝난 뒤에 쓰인다. 호출 직후에는 나타날 때까지 다시 읽는다.
- MCP 서버의 로그를 `docker compose logs`로 모을 때는 `--no-log-prefix`를 붙인다. 붙이지 않으면 `count_tool_received`가 오류를 낸다.
- `find_secrets`에 DB를 넣을 때는 전체를 `pg_dump`한 글을 넣는다. 체크포인트의 `bytea`는 16진수로 적히고, 이 함수는 그것도 찾는다. 비어 있는 출처는 오류다. base64로 다시 바뀐 비밀은 찾지 못한다.
- 실행 중에 쓰인 도구 토큰은 값을 모르므로 `token_header()`로 찾는다. `make_token()`으로 만든 토큰을 넣으면 다른 토큰은 찾지 못한다.
- 하네스의 전송을 볼 때는 `FakeOtlp.rejected()`가 비어 있는지도 본다. 다른 형식이나 경로로 보낸 것이 여기 남는다.
- 거부를 확인할 때는 `reason`까지 본다. 시험 키나 `kid`가 어긋나면 모든 호출이 `JwtAuth`로 거부되어 엉뚱한 이유로 통과한다. 신원이 빠졌거나 등록되지 않은 에이전트는 `Authorization`이다.
- "호출 0건"과 "연결되지 않음"은 대조군과 함께 본다. 같은 로그에서 정상 호출이 세어지는지, 같은 주소가 `tools` 네트워크 안에서는 닿는지 확인한다.
