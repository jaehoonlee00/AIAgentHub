---
id: T-070
title: CI를 병합 직전에 한 번만 돌려 실행 시간을 크게 줄이기
role: platform-dev
status: done
phase: 4
milestone: M2
depends_on: [T-052]
owns: [.github/workflows/, scripts/ci.py, scripts/tests/test_ci.py, docs/decisions/ADR-T070-01-ci-once-before-merge.md, CLAUDE.md, README.md, docs/03-workflow.md]
---

## 목표

무료 플랜의 GitHub Actions 사용량(한 달 약 2,000분)을 하루에 다 써서 CI가 시작되지 않았다. 저장소가 공개로 바뀌어 한도는 풀렸지만, 프로젝트 소유자가 병합 직전에 한 번만 돌리는 방식을 골랐다. CI가 도는 횟수를 크게 줄인다. 병합 조건은 낮추지 않는다.

## 산출물

- 병합하려는 커밋에서 부를 때만 도는 워크플로
- CI를 시작하고, 그 커밋에서 모두 통과했는지 확인하는 명령
- 방법별로 줄어드는 시간의 어림과 결정(ADR)
- 병합 절차 문서의 갱신

## 완료 기준

- 커밋을 올리는 것만으로는 CI가 돌지 않는다.
- 코드를 바꾼 PR은 병합되는 커밋에서 `make check`, `make check-integration`, `make e2e`가 모두 돈다.
- 돌지 않았거나 건너뛰었거나 취소된 검사가 있으면 확인 명령이 실패한다.
- `make check`가 통과한다.

## 결과

- CI는 `python3 scripts/ci.py run PR번호 커밋`이 라벨 `ci`를 붙일 때만 돈다. `check-basic`이 통과하면 `check-integration`과 `e2e`가 돌고, `check`가 셋의 결과를 모은다. `main`의 규칙 세트가 요구하는 검사가 `check` 하나라서, 이제 셋 모두가 GitHub에서도 병합 조건이 된다. 문서만 바꾼 PR은 무거운 둘을 뺀다. `main`에서는 돌지 않는다. `e2e.yml`은 `check.yml`로 합쳤다.
- `python3 scripts/ci.py verify PR번호 커밋`은 필요한 검사가 그 커밋에서 모두 `success`일 때만 0으로 끝난다.
- 12월 29일의 기록에 대면 약 2,030분이 약 800분으로 준다. 방법별 어림과 근거는 ADR-T070-01에 있다.
- `e2e`의 제한 시간을 20분에서 30분으로 늘렸다. 그날 끝 무렵에 17분까지 걸렸다.
- `CLAUDE.md`, `README.md`, `docs/03-workflow.md`는 원래 `architect`의 경로다. 병합 절차가 함께 바뀌어야 해서 이 작업이 고쳤고 `architect` 검토를 받는다.
- 검증: `make check`와 `scripts/tests/test_ci.py`. 새 워크플로는 이 PR에서 라벨을 붙여 돌려 네 작업이 모두 통과하는 것을 보았다. 커밋을 올리는 것만으로는 돌지 않고, 다른 라벨은 필수 검사를 채우지 않는 것도 확인했다.
