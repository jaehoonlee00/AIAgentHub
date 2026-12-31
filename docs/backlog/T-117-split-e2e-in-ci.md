---
id: T-117
title: CI의 종단 시험을 셋으로 나눠 함께 돌리기
role: platform-dev
status: done
phase: 5
milestone: M3
depends_on: [T-097]
owns: [.github/workflows/check.yml, scripts/ci.py, scripts/tests/test_ci.py, scripts/e2e.sh, evals/e2e/conftest.py, evals/src/aiagenthub_evals/parts.py, evals/tests/test_parts.py, infra/README.md]
---

## 목표

CI의 종단 시험이 T-097(PR 112)에서 23분 36초 걸렸고 제한은 30분이다. T-098, T-099, T-100이 시험을 더 넣으면 제한을 넘어 병합이 모두 막힐 수 있다. 셋보다 먼저, 셋이 들어온 뒤에도 여유가 있게 줄인다.

## 산출물

- 종단 시험을 셋으로 나눠 함께 돌리는 CI. 새 시험을 등록하지 않아도 어느 한 몫에 든다.
- 나눈 작업을 하나씩 확인하는 `scripts/ci.py verify`.

## 완료 기준

- 모든 시험이 정확히 한 몫에 든다. CI에서 몫마다 통과한 수의 합이 전체의 수와 같다.
- 규칙 세트와 저장소 설정을 바꾸지 않는다. 필수 검사 `check`의 이름이 그대로 채워진다.
- 나눈 작업 하나가 실패하면 `check`가 실패하고 `verify`가 1로 끝나는 것을 진짜 CI에서 본다.
- CI는 여전히 병합 직전에 한 번만 돈다(ADR-T070-01).
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 결과

**한 일.**

- CI의 `e2e`를 셋으로 나눠 서로 다른 컴퓨터에서 함께 돌린다(`.github/workflows/check.yml`의 `matrix`). 몫마다 `E2E_PART=몫/3 make e2e`를 부른다. 로컬의 `make e2e`는 그대로 전부 돈다.
- 시험은 pytest가 모은 차례대로 하나씩 돌아가며 나눈다(`evals/src/aiagenthub_evals/parts.py`). 디렉터리나 시간의 표가 없어 T-098, T-099, T-100은 CI에 아무것도 등록하지 않는다. 잘못 준 `E2E_PART`는 오류다.
- `scripts/ci.py verify`는 `e2e (1)`, `e2e (2)`, `e2e (3)`을 하나씩 본다. 몫의 수가 워크플로와 다르면 `make check`가 실패한다.
- `check-integration`의 제한을 20분에서 30분으로 늘렸다. PR 112에서 17분 1초로 이미 가까웠다. 나누는 것은 `docs/backlog/inbox/T-117-split-integration-tests.md`로 제안했다.

**고른 까닭.** 제한만 늘리면 병합 하나가 기다리는 시간이 시험과 함께 는다. 디렉터리로 나누면 새 디렉터리를 빠뜨리지 않게 하는 장치와 균형을 맞추는 일이 따로 든다. 넷 이상으로 나눠도 통합 시험이 17분이라 전체는 빨라지지 않는다.

**검증.**

- 모으기만 해서 세 몫(37, 36, 36개)을 합치면 전체 109개와 같다.
- 진짜 CI(커밋 7045e31): 작업 시간이 6분 33초, 8분 39초, 9분 55초다. 나누기 전에는 23분 36초였다. 통과한 수는 37, 36, 36개로 합이 109개다.
- 뒤의 여유: 시험이 도는 시간의 합이 지금 24분쯤이다. T-098, T-099, T-100이 스무 개를 더하고 하나에 40초가 든다고 넉넉히 보면 13분이 늘어, 고르게 나뉠 때 몫마다 13분쯤이다. 제한은 30분 그대로다.
- 한 몫이 실패할 때(임시 커밋 d0dead9): `e2e (2)`만 실패시키자 `check`가 실패하고, PR이 `blocked`이고, `verify`가 1로 끝났다. 다른 두 몫은 끝까지 돌았다.
- 문서만 바꾼 것으로 볼 때(임시 커밋 19b7ee9): `e2e`가 통째로 건너뛰어지고 `check`가 성공했다. 그 PR은 코드를 바꿨으므로 `verify`는 1로 끝났다. 임시 커밋 둘은 되돌렸다.
- 규칙 세트와 저장소 설정은 바꾸지 않았다. 실제 모델은 부르지 않았다.

**가정한 것과 확인하지 못한 것.**

- 시험이 늘거나 줄면 몫이 바뀐다. 앞의 시험이 남긴 것에 기대는 시험이 있으면 그때 드러난다. `infra/README.md`에 적었다.
