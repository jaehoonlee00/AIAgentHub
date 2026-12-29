---
id: T-060
title: 하네스 시험의 정리 (pending으로 물러나는 길 지우기, 남긴 판의 줄이 없는 때의 시험)
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: []
owns: [services/harness/tests/]
---

## 목표

PR 57(T-043)의 검토가 막지 않는 제안으로 남긴 것 가운데 하네스의 시험을 고치는 둘을 한다. T-059가 댓글을 처리하면서 작업으로 옮겼다. 동작을 바꾸지 않는다.

## 산출물

- `services/harness/tests/conftest.py`에서 도구 파일을 `contracts/pending/tools`에서 찾는 길을 지운다. T-042가 파일을 `contracts/tools/`로 옮겨 더 쓰이지 않는다.
- `record_packages`가 남긴 판의 줄을 다시 읽었는데 줄이 없는 때(`services/harness/src/aiagenthub_harness/context.py`의 "남긴 판의 줄이 없다")를 보는 단위 시험을 하나 더한다. `runtime` 역할로는 줄을 지울 수 없어 진짜 DB로는 만들기 어렵다. 가짜 연결로 본다.

## 완료 기준

- `services/harness/src/`를 고치지 않는다.
- `make check`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- M2 검증(T-053)이 이 작업을 기다리지 않는다. 다른 작업과 `owns`가 겹치지 않는 때에 돌린다.
- 같은 검토의 나머지 제안은 T-059가 계약에 적었다(`docs/decisions/ADR-T059-01-semantic-query-and-harness-decided-by-code.md`).
