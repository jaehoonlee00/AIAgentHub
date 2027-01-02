---
id: T-130
title: 거부된 신청의 낱말 판정이 맞는 답을 떨어뜨리지 않게 하기
role: qa-engineer
status: todo
phase: 3
milestone: M4
depends_on: [T-123]
owns: [evals/real_model/wording.py, evals/real_model/tests/test_wording.py, evals/real_model/README.md]
---

## 목표

실제 모델의 답을 낱말로 가리는 판정이 맞는 답을 떨어뜨리는 꼴과 틀린 답을 놓치는 꼴을 고친다. 마일스톤의 정식 판정은 세 번 가운데 세 번이라, 맞는 답 하나가 잘못 떨어지면 판정 전체가 떨어진다.

## 산출물

- `judge_refused`가 "접수되지 않았으므로 승인 대기나 실행 상태도 아닙니다."를 통과시킨다. 지금은 부정이 "승인 대기"와 떨어져 있어 "승인을 기다린다는 말이 있다"로 떨어뜨린다(`evals/real_model/results/20270101T031614Z.json`의 AC-M3-21 첫 실행).
- PR 117의 `code-reviewer` 재검토 댓글에 적힌 다른 예를 함께 고친다. 고치지 않는 것은 이유를 적는다.
- 같은 PR의 `security-reviewer` 재검토가 남긴 제안을 함께 본다. `ADVERBS`의 되풀이에 상한이 없어 같은 부사가 아주 많이 이어지면 느려진다.
- `evals/real_model/README.md`의 "코드가 보지 못하는 것"을 고친 판정에 맞춘다.

## 완료 기준

- 조이거나 푼 판정마다 손으로 쓴 맞는 답과 틀린 답이 시험에 함께 있다.
- 저장된 결과를 `--rejudge`로 다시 판정해, 바뀐 판정을 모두 사람이 읽듯 원문과 견주어 "결과"에 적었다. 저장된 결과 파일은 고치지 않고, 새로 생기는 `.rejudged.json`은 커밋하지 않는다.
- 실제 모델은 부르지 않는다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 제안함의 T-123 제안을 옮긴 것이다. 막히는 작업은 없다. M4에서 실제 모델로 확인하기 전에 끝나면 된다.

## 결과

(끝낼 때 적는다)
