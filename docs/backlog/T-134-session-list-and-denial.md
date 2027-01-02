---
id: T-134
title: 세션 목록과 이벤트의 거부 까닭
role: backend-dev
status: todo
phase: 4
milestone: M4
depends_on: [T-129]
owns: [services/api/, services/harness/]
---

## 목표

화면이 대화를 고르고, 거부된 신청의 까닭을 모델의 글에 기대지 않고 보이게 한다. 둘 다 계약에 이미 있다(`contracts/api/openapi.yaml`의 `GET /v1/sessions`, `contracts/harness/event.schema.json`의 `denial`).

## 산출물

- 진입 API의 `GET /v1/sessions`: `own`, 운영자에게만 `others`(남의 것 가운데 가장 최근 실행이 중단되거나 실패한 것). 이름, 순서, 상한은 `docs/decisions/ADR-T128-04-session-list.md`.
- 하네스의 `tool.completed`에 `denial`(`docs/decisions/ADR-T128-05-denial-reason-in-event.md`).
- PR 137의 남은 제안: `services/api/`의 `identity.py`에서 `iat`를 견주는 식을 `iat > time.time() + 60`의 꼴로 바꾼다. 아주 큰 정수에서 넘치지 않는다. 같은 일을 T-135와 T-140이 자기 파일에서 한다.

## 완료 기준

- 운영자가 아닌 사람의 답에 남의 것이 없고, 요청에 적은 이름이나 모르는 인자가 결과를 바꾸지 않는다. 운영자에게도 남의 완료되거나 도는 대화는 나오지 않는다.
- `denial`의 값마다 시험이 있다. **모델에게 간 글, 스팬, 로그가 앞과 같다는 것을 시험이 본다.** 그래서 실제 모델을 다시 부르지 않는다. 바꾸게 되면 `docs/prd/prd-m3.md` 5.3절의 회귀 묶음을 병합 전에 돌린다.
- `denial`이 없는 옛 이벤트도 읽힌다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `security-reviewer`(남의 대화의 목록)와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-10, 11, 14, 17, 18. 화면은 계약의 예로 먼저 만들므로 T-142 전에만 병합되면 된다.

## 결과

(끝낼 때 적는다)
