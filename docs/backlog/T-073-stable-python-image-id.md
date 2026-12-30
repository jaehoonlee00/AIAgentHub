---
id: T-073
title: 바뀐 것이 없으면 make up이 파이썬 서비스를 다시 만들지 않게 하기
role: platform-dev
status: doing
phase: 4
milestone: M2
depends_on: [T-051, T-065]
owns: [infra/compose.yaml, infra/tests/test_compose.py, infra/README.md, docs/decisions/ADR-T045-01-config-change-stops-tool-calls.md, docs/backlog/inbox/]
---

## 목표

아무것도 바꾸지 않아도 이미지를 만들 때마다 `aiagenthub-python:local`의 ID가 달라져, `make up`을 다시 부르면 `runtime`과 `expense-ledger`가 매번 다시 만들어진다. 원인을 찾아 고친다. 같은 경로의 작은 일 둘(T-051의 검토에서 나온 둘째와 셋째)을 함께 한다. 조정자가 제안함의 셋을 묶어 번호를 붙였다.

## 산출물

- `infra/compose.yaml`: 바뀐 것이 없으면 이미지 ID가 그대로이게 한다.
- `infra/tests/test_compose.py`: 위의 것과, `evals/real_model/compose.eval.yaml`이 `infra/compose.yaml`과 맞물리는지 보는 시험.
- `infra/README.md`: 바뀐 동작과 평가 구성 한 줄.

## 완료 기준

- 바꾼 것 없이 `make up`을 두 번 부르면 `runtime`과 `expense-ledger`의 컨테이너가 그대로다. 시험이 이것을 본다.
- 다른 Docker(옛 이미지 저장소)에서도 원인이 같은지 확인한다.
- 평가 구성의 서비스 이름이나 컨테이너 안의 경로가 어긋나면 시험이 실패한다.
- `make check`와 `make check-integration`이 통과한다. `code-reviewer`와 `security-reviewer` 검토를 받았다.

## 결과

(끝낼 때 채운다)
