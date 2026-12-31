---
id: T-102
title: M3 단계 1의 통합 검증 보고와 시연 절차
role: qa-engineer
status: done
phase: 5
milestone: M3
depends_on: [T-089, T-098, T-099, T-100, T-101]
owns: [docs/prd/m3-verification.md, docs/prd/m3-demo.md, evals/]
---

## 목표

단계 1(승인받아 한 번만 실행)의 자동 기준과 시연 기준이 채워졌는지 확인해 보고로 남기고, 사람이 따라 할 시연 절차를 쓴다.

## 산출물

- `docs/prd/m3-verification.md`: AC-M3-01~16과 AC-M3-22의 자동 쪽을 기준마다 "통과"나 "실패"로, 근거(시험 파일, 돌린 명령)와 함께 적는다. `docs/architecture/m3.md` 10절의 "확인하지 못한 것" 표를 줄마다 다시 보아 확인된 것과 여전히 못 본 것을 가린다.
- AC-M3-17: 진짜 Langfuse를 띄워 AC-M3-02의 세션을 열고 화면을 남긴다. 남기는 곳과 방식은 M2의 검증(T-053)을 따른다. 화면에 비밀이 없어야 한다.
- `docs/prd/m3-demo.md`: `docs/prd/prd-m3.md` 4.2절의 열한 단계를 명령으로. 끝까지 따라 해 적힌 값과 같은지 본다.
- 알려진 한계: 접수 뒤 재개가 계약에서 거부되는 경우(T-099), 단계 1의 신원, 서비스 사이의 평문(`m3.md` 6절의 "남는 위험").

## 완료 기준

- 자동 기준마다 판정이 있고, 실패는 실패로 적는다. 판정을 고쳐 통과시키지 않는다. 구현의 문제는 `docs/backlog/inbox/`에 제안하고 조정자에게 알린다.
- 시연 절차를 처음의 원장에서 끝까지 따라 했다.
- `make check`, `make e2e`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus.
- 실제 모델은 부르지 않는다. 실모델 기준은 T-103이다.

## 결과

**단계 1의 자동 기준 16개, 시연 기준(AC-M3-17), AC-M3-22의 자동 쪽이 모두 통과했다.** 실패한 기준은 없다. 실제 모델이 필요한 AC-M3-18~21과 AC-M3-22의 실모델 쪽은 T-103이 판정하므로 단계 1이 끝났다는 판정은 아니다. 근거는 `docs/prd/m3-verification.md`에 있다.

**돌린 것** (새로 복제한 `main` 00fcc5f)

- `make check`: 2786 passed, 2 skipped. `make check-integration`: 574 passed. `make e2e`: 셋으로 나눠 45, 44, 44 passed(133개 모두).
- `docs/prd/m3-demo.md`를 처음의 원장에서 끝까지 따라 했고 적힌 값과 같았다. 진짜 Langfuse의 화면 둘을 `evals/demo/images/`에 남겼다(비밀 없음).
- M2의 시연 기준 AC-M2-13도 M3의 구성에서 다시 확인했다.

**만든 것**

- `docs/prd/m3-verification.md`, `docs/prd/m3-demo.md`
- 시연 도구: `evals/demo/ledger.py`(원장 보기), `writer-pause.yaml`(커밋 앞에서 멈추기), `ask.py`의 M3 질문과 `--user`, `--session`, `show.py`의 전용 결과 보기

**찾아서 고친 것**

- M2 시연 7절의 명령(`evals.demo.transfer`)이 M3에서 깨져 있었다. 한도, 허용 목록, 감사 기록의 까닭이 바뀌었는데 그 명령을 진짜 구성에서 돌리는 시험이 없어 드러나지 않았다. 고치고 다시 돌렸다. `docs/prd/m2-demo.md`(owns 밖)의 7절 표와 2절에 몇 줄을 맞췄다.

**남긴 것**

- 설계 문서에 옮겨 적을 것은 `docs/backlog/inbox/T-102-write-back-verified-items.md`에 제안했다.
- 알려진 한계와 확인하지 못한 것은 보고의 같은 이름의 절에 있다.

**T-103에게**: 보고의 "T-103이 판정"이라고 적은 다섯 줄과 `m3-demo.md`의 **[실모델]** 표시가 이어받을 자리다.
