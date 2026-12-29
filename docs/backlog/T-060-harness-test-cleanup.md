---
id: T-060
title: 하네스 시험의 정리 (pending으로 물러나는 길 지우기, 남긴 판의 줄이 없는 때의 시험)
role: backend-dev
status: done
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

## 결과

- 날짜: 2026-12-29
- 브랜치: `claude/project-thread-wt85ah` (프로젝트 스레드의 세션은 푸시할 브랜치가 정해져 온다)

**한 일**

- `services/harness/tests/conftest.py`: `ledger_tools_file()`을 지웠다. `tools_dir` 픽스처는 `contracts/tools/expense-ledger.json`을 바로 베낀다. `contracts/pending/tools`를 보는 곳은 하네스의 시험에 남아 있지 않다.
- `services/harness/tests/test_context_units.py`: `test_record_packages_refuses_when_the_recorded_row_is_gone`을 더했다. 줄을 돌려주지 않는 가짜 연결(`NoRows`)로 `record_packages`를 부르고, `ContextStartupError("남긴 판의 줄이 없다")`가 나는 것, 넣는 명령 뒤에 그 판을 다시 읽은 것, `context.record_mismatch` 로그가 남지 않는 것을 본다. DB 없이 돌아 `make check`에 든다.
- `services/harness/src/`는 고치지 않았다.

**검증**

- `make check` 통과(1048 passed, 1 skipped).
- `make check-integration`에서 하네스의 시험을 포함해 197개가 통과했다. `infra/tests/test_compose.py`의 13개는 클라우드 세션에서 `BUILD_CA_FILE` 없이 돌려 이미지 빌드가 인증서 오류로 실패했고, `BUILD_CA_FILE=/root/.ccr/ca-bundle.crt`를 주고 그 파일만 다시 돌려 33개가 모두 통과했다.

**가정한 것**

- 가짜 연결은 `record_packages`가 쓰는 것(`pool.connection()`, `execute`, `fetchone`)만 흉내 낸다. 풀과 연결의 다른 동작은 진짜 DB를 쓰는 `test_context.py`의 시험이 본다.
