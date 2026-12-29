---
id: T-017
title: 전체를 띄우고 질문 하나를 끝까지 돌리기
role: platform-dev
status: doing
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

(끝낼 때 채운다)
