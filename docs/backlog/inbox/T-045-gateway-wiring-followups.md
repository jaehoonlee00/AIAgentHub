# 게이트웨이에 검사를 건 뒤에 남은 것

- 제안한 작업: T-045
- 필요한 역할: qa-engineer (T-047)
- 고칠 경로: evals/src/aiagenthub_evals/audit.py, evals/e2e/conftest.py

T-062가 architect의 몫을 처리하고 나머지를 작업 파일로 옮겼다(T-049, T-063, T-064). 아래는 T-047이 하고 있는 것이라 남긴다. T-047이 병합되면 이 파일을 지운다.

## 무엇이 왜 필요한가

- `evals/src/aiagenthub_evals/audit.py`의 `judge`는 검사가 막은 호출(`error`가 `mcp: mcpGuardrails rejected:`로 시작)을 "허용, 실패"로 읽는다. 계약의 "읽기" 표 둘째 줄을 넣는다.
- `evals/e2e/conftest.py`의 `restore`는 `gateway`, `expense-ledger`, `runtime`만 다시 띄운다. `contract-check`를 멈추거나 패키지와 설정을 바꿔 다시 띄우는 시험을 넣으면 `contract-check`도 되돌려야 한다. 게이트웨이의 설정을 바꾸는 시험은 `gateway`와 `contract-check`를 함께 다시 띄운다(ADR-T045-01).
- 판정 기록은 `contract-check` 컨테이너의 `/var/log/contract-check/decisions.jsonl`에 있다. 볼륨은 그 컨테이너에만 붙는다. 읽을 때는 감사 기록처럼 `docker compose cp`를 쓴다.

## 이것이 없으면

첫 항목이 없으면 계약의 거부를 "허용, 실패"로 읽는 종단 시험이 생긴다.
