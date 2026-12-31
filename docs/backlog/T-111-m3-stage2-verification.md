---
id: T-111
title: M3 단계 2의 통합 검증과 M3의 판정
role: qa-engineer
status: todo
phase: 5
milestone: M3
depends_on: [T-109, T-110]
owns: [docs/prd/m3-verification.md, docs/prd/m3-demo.md, evals/]
---

## 목표

단계 2의 구성에서 모든 자동 기준을 진짜 신원으로 다시 돌리고(AC-M3-31), M3의 완료 여부를 판정한다.

## 산출물

- AC-M3-23~30의 판정과 근거.
- AC-M3-31: 단계 2의 구성에서 AC-M3-01~22의 자동 쪽과 M1, M2의 자동 기준을 다시 돌린다. AC-16의 문자열 찾기에 Keycloak의 클라이언트 비밀, 금고의 토큰, 금고가 내준 DB 자격증명, 사용자의 로그인 토큰을 더하고, 트레이스, 감사 기록, 세션 저장소, 신청의 저장소, 서비스의 로그에서 찾는다. 로그인 토큰은 서명 부분까지 찾고, 거부된 토큰(만료, 틀린 서명)을 낸 요청을 넣는다. 지금의 시험은 받아들여진 토큰의 머리 부분만 찾는다(PR 130의 보안 검토).
- `docs/prd/m3-verification.md`에 단계 2의 판정과 **M3의 완료 여부를 한 문단으로**. `docs/prd/m3-demo.md`에 단계 2의 절차(로그인해 토큰 받기, 금고에서 비밀번호 바꾸기)를 더하고 끝까지 따라 한다.
- `docs/architecture/m3.md` 10절의 단계 2의 "확인하지 못한 것"을 줄마다 다시 보아 검증 보고에 적는다. `m3.md`는 고치지 않는다.

## 완료 기준

- 기준마다 판정이 있고, 실패는 실패로 적는다. 판정을 고쳐 통과시키지 않는다.
- 실제 모델을 부르지 않는다. 단계 2는 모델에 가는 글을 바꾸지 않는다(PRD 5.2절). T-105~T-108 가운데 모델에 가는 글을 바꾼 것이 있었으면 그 작업이 회귀 묶음을 돌렸는지 PR에서 확인하고, 돌리지 않았으면 조정자에게 알린다.
- `make check`, `make e2e`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 받아들인 한계는 판정에서 한계로 적는다(ADR-T104-01, ADR-T104-02의 "받아들인 위험"). 역할을 뺀 뒤 600초까지 옛 권한이 산다. 300초를 넘겨 도는 실행의 신청은 거부된다. 운영자가 재개한 실행이 전용 신청을 잇지 못하는 것은 한계가 아니라 사람이 정한 것이다(ADR-0017).
- 금고가 내준 비밀번호는 `evals/e2e/vault/conftest.py`의 `Vault.password`, `passwords`가 `Secret`으로 준다. AC-16에 더할 때 쓰려면 함께 쓰는 자리로 옮긴다. 교체하거나 `up.sh --stage2`를 부르면 값이 바뀐다. 바뀌기 전의 값도 찾으려면 그때그때 모은다(T-110).
- 금고가 없는 동안의 승인은 승인 창구가 신청을 읽는 데서 끝난다. 승인 창구의 기록에 `attempt`가 남지 않고, 책임지는 부서가 없는 사람도 403이 아니라 503 `credentials_unavailable`을 받는다. 계약대로다(`contracts/approvals/README.md`의 3번). 원인은 답의 `code`와 실행 서비스의 로그 `credentials.unavailable`에서 본다(T-110).
- 시연 절차의 비밀번호 교체는 `infra/tools/vault.sh rotate ledger-writer` 하나다. 서비스를 다시 띄우지 않는다. 로그에 `credentials.connect_failed` 다음 `credentials.read`가 남는 것이 정상이다(T-110).

## 결과

(끝낼 때 채운다)
