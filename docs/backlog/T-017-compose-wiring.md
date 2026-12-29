---
id: T-017
title: 전체를 띄우고 질문 하나를 끝까지 돌리기
role: platform-dev
status: done
phase: 4
milestone: M1
depends_on: [T-007, T-008, T-009, T-010, T-011, T-012, T-013, T-014, T-015]
owns: [infra/, Makefile, .env.example, .github/, scripts/, evals/e2e/conftest.py, evals/e2e/smoke/]
---

## 목표

따로 만든 모듈을 처음으로 이어 붙인다. 가짜 모델로 질문 하나가 진입 API부터 도구, 답까지 가는 것을 확인하고, 뒤의 종단 시험이 쓸 구성을 만든다.

## 산출물

- `make up`으로 모든 서비스를 띄운다. `migrate`가 끝난 뒤에 `runtime`과 `expense-ledger`가 뜬다. Langfuse를 함께 띄우는 명령을 따로 둔다.
- 시험 구성. 운영 구성 위에 가짜 모델 둘, 가짜 OTLP 서버, 게이트웨이의 시험 설정, 시험 키, `expense-tester`의 정의, 도구 지연을 덧붙인다. 배포용 키를 쓰지 않는다. 게이트웨이나 MCP 서버의 포트를 밖에 열지 않고, 경계로 직접 보내는 시험은 `boundary`에 붙인 시험용 컨테이너에서 한다.
- `evals/e2e/conftest.py`: 구성을 띄우고 내리기, `runtime` 강제 종료와 다시 띄우기, 게이트웨이 멈추기, 모델 설정 바꾸기, 에이전트 정의 바꾸기, 도구 지연 켜고 끄기. T-018과 T-019가 이 파일을 함께 고치지 않게 여기서 다 갖춘다. 컨테이너를 다시 만들면 앞선 로그가 사라지므로 `tool.received`를 셀 로그는 따로 모은다.
- `make e2e`: 시험 구성을 새 볼륨으로 띄워 `evals/e2e/`를 돌리고 내린다. Compose 프로젝트 이름을 따로 써서 개발용 컨테이너와 볼륨을 건드리지 않는다. pytest 표시 `e2e`를 붙인다.
- CI에 `make e2e`를 도는 job. `services/`, `packages/`, `contracts/`, `db/`, `infra/`, `evals/`, 의존성이 바뀐 PR에서만 돈다. 실패하면 서비스 로그를 볼 수 있다.
- 연결 시험 하나(`evals/e2e/smoke/`).

## 완료 기준

- 깨끗한 복제본에서 `MODEL_*`에 시험용 값을 주면 `make up`이 끝나고 `/healthz`가 정상이다. 값이 없으면 빠진 변수의 이름을 밝히고 멈춘다. 필수 검사를 풀거나 기본값을 넣지 않는다(`contracts/common.md`).
- `make e2e`의 연결 시험이 통과한다. 가짜 모델에 정해진 도구 호출 셋이 실제 게이트웨이와 원장을 거치고, 세션이 `completed`가 되며, 감사 기록에 허용된 호출 셋이 있다.
- CI의 세 job이 초록이다. `make e2e`에 걸린 시간을 결과에 적는다.
- T-009의 네트워크와 변수 검사가 전체 구성에서도 통과한다.
- `security-reviewer` 검토를 받았다. `make check`가 통과한다.

## 참고

- 모듈이 어긋난 것을 찾는 작업이다. 다른 모듈의 한두 줄은 `docs/03-workflow.md`에 따라 여기서 고치고, 계약의 문제는 `architect`에게 넘긴다. T-016이 `services/harness/`에서 진행 중이면 그 경로는 고치지 않고 `inbox/`에 제안한다.
- 이 저장소는 비공개라 CI 실행 시간에 한도가 있다. 그래서 경로를 걸러 돈다. 유료로 늘려야 하면 사람에게 묻는다.
- T-008, T-009, T-012, T-015의 "결과"에 이 작업이 알아야 할 것이 적혀 있다. 시작할 때 읽는다.
- 가짜 서버를 컨테이너로 띄우려면 파이썬 이미지에 `evals` 패키지가 있어야 한다. 지금 이미지에 있는지 먼저 본다.
- `AGENT_DEFS_DIR`은 디렉터리 하나다. 시험 구성에서는 `packages/agent-defs/`와 `evals/agent-defs/`의 정의를 한자리에 모아 붙인다. 운영 구성에는 `expense-tester`를 넣지 않는다.

## 결과

**한 일**

- `make up`이 모든 서비스를 띄운다. Compose 프로필을 없앴고 `migrate`가 성공해야 `expense-ledger`와 `runtime`이 뜬다. `MODEL_*`가 없으면 `runtime`이 시작하지 않고, `make up`이 빠진 변수의 이름이 적힌 로그를 보여 주고 실패한다(`infra/tools/up.sh`).
- `make up-langfuse`가 Langfuse의 비밀을 만들고 함께 띄운다. `otlp.env`의 두 값은 `runtime`에만 간다. `make down`은 Langfuse까지 내린다.
- 시험 구성 `infra/compose.e2e.yaml`, 공용 도구 `evals/e2e/conftest.py`, `make e2e`(`scripts/e2e.sh`), CI의 `e2e` job(`.github/workflows/e2e.yml`), 연결 시험 `evals/e2e/smoke/`. 쓰는 법은 `infra/README.md`의 "종단 시험"에 있다.
- 모듈끼리 어긋난 곳은 찾지 못했다. 다른 모듈의 코드는 고치지 않았다.

**정한 것**

- 가짜 서버는 파이썬 이미지의 단계 `test`(`aiagenthub-python-test:local`)에만 넣는다. 실제로 띄우는 이미지에는 `evals`가 없다.
- 시험 구성은 한 번 띄워 모든 시험이 함께 쓴다. 시험은 세션 ID로 자기 것을 고르고, 바꾼 것(죽인 서비스, 모델 설정, 정의, 지연, 각본)은 시험이 끝나면 `conftest.py`가 되돌린다.
- 시험 구성은 `.env`를 읽지 않고(`ENV_FILE=`), 구성이 읽는 변수는 셸에 있어도 지운다. 내려받는 곳을 바꾸는 변수만 받는다. 모델 키는 실행마다 새로 만든다.
- 종단 시험의 포트는 정해 두었다(18000, 15432, 19201, 19211, 19202). `runtime`을 다시 만들어도 주소가 같아야 해서다.
- `make up-langfuse`는 셸의 `OTEL_EXPORTER_OTLP_TRACES_*`를 지우고 부른다. 주소만 셸의 것이 되면 Langfuse의 키가 그 주소로 간다(보안 검토의 지적).
- `infra/langfuse/compose.yaml`이 비밀을 읽는 디렉터리를 `LANGFUSE_LOCAL_DIR`로 바꿀 수 있게 했다. 구성 시험이 개발용 비밀을 읽지 않게 하려는 것이다.

**검증**

- `make check`, `make check-integration`, `make e2e`가 통과한다. CI의 세 job이 초록이다.
- `make e2e`는 클라우드 세션(4코어)에서 이미지가 있을 때 약 70초, CI에서 이미지를 만드는 것까지 약 2분 40초다. 시험은 일곱이다.
- 연결 시험: 가짜 모델의 도구 호출 셋이 실제 게이트웨이와 원장을 거쳐 실제 금액을 돌려주고, 세션이 `completed`가 되고, 감사 기록에 허용된 호출 셋이 있고, 스팬 여덟이 계약의 스키마를 지난다.
- `test_controls.py`가 공용 도구를 하나씩 쓴다. 지연 중 SIGKILL과 재개(첫 도구는 전체에서 한 번), 게이트웨이 멈추기, 둘째 모델과 바꾼 정의, 경계로 직접 부르기(허용, 거부, `expense-tester`, `runtime` 자리에서 원장에 닿지 않음), `expense-tester`의 실행.
- `infra/tests/test_compose.py`가 T-009의 변수, 포트, 네트워크, 붙는 파일 검사를 세 구성(플랫폼만, Langfuse를 합친 것, 종단 시험)에서 돌린다. 네트워크 분리는 Langfuse를 합친 전체를 띄워 본다. `make up`과 같은 명령으로 띄워 `/healthz`를 보고, `MODEL_*`를 뺐을 때 이름이 나오는 것도 본다.
- 손으로 `make up-langfuse`에 가짜 모델을 붙여 질문 하나를 돌렸다. 진짜 Langfuse에서 세션 ID로 스팬 여덟(실행 1, 모델 4, 도구 3)이 조회됐다. T-016이 확인하지 못한 것이다.
- `code-reviewer`와 `security-reviewer`가 검토했고 막는 지적은 없었다. 결과는 PR 27에 있다.

**T-018, T-019가 알아 둘 것**

- 픽스처는 `stack` 하나다. 예시는 `evals/e2e/smoke/test_controls.py`다. `conftest.py`를 import할 수는 없으므로 주소는 `stack.model_url`, `stack.model_2_url`, `stack.gateway_url`, `stack.ledger_url`을 쓴다.
- `stack.tool_calls()`와 `stack.audit()`은 그 시험이 시작된 뒤의 것만 준다. 컨테이너를 다시 만들어도 이어서 센다.
- 직접 호출은 `stack.call_tool(make_token(...), 도구, 입력)`이다. `boundary`의 시험용 컨테이너에서 나간다. 돌려주는 `call_id`와 `trace_id`로 감사 기록을 찾는다.
- AC-16이 뒤질 곳: `stack.logs(서비스)`, `stack.services()`, `stack.audit_text()`, `stack.database_dump()`, `stack.otlp.raw()`, `stack.model.requests()`. 찾을 값은 `stack.model_key`, `stack.private_key_file`, `token_header()`다. 가짜 서버 셋과 `boundary-client`의 로그는 비어 있어 `find_secrets`에 그대로 넣으면 오류다.
- 지연을 켜거나 모델을 바꾸면 컨테이너를 다시 만든다. 한 번에 3~7초가 든다.

**알려진 한계**

- Docker가 네트워크에 나눠 주는 주소 범위는 서른 개쯤이다. 개발용 구성, 종단 시험, `make check-integration`을 한꺼번에 띄우면 모자랄 수 있다(`infra/README.md`). CI는 job이 나뉘어 있어 겪지 않는다.
- `fake-model`은 `edge`에 붙어 바깥으로 나갈 수 있다. 받는 것은 실행마다 새로 만든 시험 키와 합성 대화뿐이다.
- `make up-langfuse` 뒤에 `make up`을 부르면 Langfuse는 떠 있지만 `runtime`은 `.env`의 주소로 돌아간다.

**확인하지 못한 것**

- arm64, macOS의 Docker Desktop, rootless Docker.
- 실제 모델(T-020, T-022). 환경에 `MODEL_*`가 없다.
- CI에서 `e2e`가 실패했을 때의 로그 출력. 같은 파일을 로컬에서 만들어 본 것까지다.

**새로 생긴 일**: 없다. **사람 결정이 필요한 것**: 없다.
