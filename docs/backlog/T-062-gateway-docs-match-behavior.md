---
id: T-062
title: 게이트웨이와 검사 서비스의 설계 문서를 지금 동작에 맞추기
role: architect
status: done
phase: 4
milestone: M2
depends_on: [T-045, T-059]
owns: [docs/architecture/m2.md, docs/decisions/, docs/03-workflow.md, contracts/README.md, contracts/common.md, contracts/tools/README.md, contracts/gateway/README.md, contracts/gateway/audit-record.schema.json, infra/README.md, docs/backlog/]
---

## 목표

T-045가 게이트웨이에 검사 서비스를 붙이면서 설계 문서 몇 곳이 지금 동작과 반대로 읽히게 됐다. T-049와 M2 검증(T-053)이 문서를 읽고 판정하므로 그 전에 맞춘다. 조정자가 번호를 붙이는 것까지 맡겼다.

- `docs/backlog/inbox/T-045-gateway-wiring-followups.md`의 architect 몫, `T-044-contract-check-followups.md`에 남은 것.
- 설정 파일을 바꿔치기한 뒤 `gateway`나 `contract-check` 하나만 다시 띄우면 규칙이 갈리는 틈을 M2에서 그대로 둘지.

## 완료 기준

- 코드를 바꿔야 하는 결정은 여기서 고치지 않고 작업 파일로 만든다. 수용 기준의 뜻과 범위를 바꾸지 않는다.
- T-046(`packages/agent-defs/`)과 T-047(`evals/src/`, `evals/tests/`, `evals/e2e/conftest.py`, `evals/README.md`, `infra/compose.e2e.yaml`, `scripts/e2e.sh`)의 경로를 건드리지 않는다.
- `make check`가 통과한다. `code-reviewer`, `architect`(작성자와 다른 서브에이전트), `security-reviewer` 검토를 받았다.

## 결과

- 날짜: 2026-12-29
- 브랜치: `claude/project-thread-0o0fec` (프로젝트 스레드의 세션은 푸시할 브랜치가 정해져 온다)

**정한 것**

- 도는 동안 설정이 바뀌면 검사 서비스가 답하지 않는 것(T-045의 코드)을 ADR-T045-01로 남겼다. 버린 대안 다섯도 거기에 있다.
- 바꿔치기한 뒤 한쪽만 다시 띄우는 틈은 M2에서 **그대로 둔다.** 계약이 걸린 도구가 모의 도구 하나이고 운영 설정이 아무에게도 열지 않아 검사 없이 실행될 업무가 없다. 업무 데이터를 바꾸는 도구를 열기 전이나 폐쇄망 배치의 설정 변경 절차를 정할 때 가운데 먼저 오는 때에 구조로 닫는다.
- 호출 id 헤더가 둘이라 `audit.call_id`가 목록인 감사 기록은 스키마를 실제 기록에 맞춘다. 실행되지 않은 호출의 기록에서만 받는다. 게이트웨이의 설정을 바꿔 글자열로 만드는 길은 고르지 않았다. 기록에는 받은 것이 그대로 남는 편이 낫고, 기준 설정과 두 설정을 함께 바꿔야 한다. 읽는 코드는 T-063이다.
- `contracts/pending/`은 지금 없다고 적고, 다시 필요할 때 만드는 방법은 남겼다. ADR-T034-05는 그때의 기록이라 고치지 않았다.

**한 일**

- `docs/architecture/m2.md`: 6절의 허용 규칙(두 겹으로 막는다), 8절의 생략한 것(확인하지 않는 범위를 "같은 파일을 보고 있는지"로 좁힘), 4절의 실패 표, 7절의 호출 수와 AC-M2-15의 절 이름, 9절과 10절의 옛 경로. 10절에서 T-045가 확인한 셋을 "확인하지 못한 것"에서 뺐다.
- 계약: `contracts/README.md`(`pending/`), `contracts/tools/README.md`(겹친 키의 전제가 확인됐다), `contracts/common.md`(`CONTRACT_CHECK_GATEWAY_CONFIG`), `contracts/gateway/README.md`(남는 틈, 목록인 호출 id), `audit-record.schema.json`.
- ADR-T034-03과 ADR-T059-01에 뒤에 바뀐 것을 덧붙였다. `docs/03-workflow.md`의 `pending/` 설명을 고쳤다.
- `infra/README.md`: `git checkout`으로 바뀐 때에 관한 글이 반대로 적혀 있던 것을 고쳤다. 하나만 다시 **시작**해도, `make up`을 해도 틈이 생긴다는 것을 적었다.
- 제안함: T-044와 T-059의 제안 파일을 지웠다. T-045의 것은 T-047이 하고 있는 항목만 남겼다. T-049에 겹친 키를 확인하는 방법과 `call_failed`의 자동 시험을 옮겼다. T-055에서 이미 확인된 항목(묶음 요청)을 뺐다.

**제안과 다르게 본 것**

- T-045의 제안은 `m2.md` 7절의 호출 수 식에 검사 서비스의 조회가 빠졌다고 했다. 식에는 `lookups`로 이미 들어 있었다. 식은 그대로 두고 예와 셈이 맞는 조건을 더했다.
- T-044의 제안에 있던 "`request_budget_transfer`가 `inputSchema`에 없는 항목을 거부하는지"는 이미 정해져 있다. 도구 파일이 `additionalProperties: false`이고 서버가 그대로 검증한다(`contracts/tools/README.md`의 "공통 규칙"). 새로 할 일이 없다.

**확인한 것**

- Docker 29.10.2에서 파일 하나를 붙인 컨테이너는 바꿔치기한 뒤에도 옛 내용을 보고, `docker restart`만 해도, 프로세스가 죽어 재시작 정책(`on-failure`)으로 다시 떠도 새 내용을 본다. 디렉터리를 붙이면 다시 시작하지 않아도 새 내용을 본다. 작은 컨테이너로 한 번 보았다.
- 고친 스키마가 목록인 거부 기록을 받고, 목록인 허용 기록과 계약 위반 기록을 받지 않는다. 손으로 만든 기록으로 보았다. 진짜 기록으로 보는 시험은 T-063이다.

**새로 생긴 일**

- `docs/backlog/T-063-audit-call-id-list-reader.md` (`qa-engineer`)
- `docs/backlog/T-064-gateway-followups-platform.md` (`platform-dev`)
- `docs/backlog/T-065-make-up-recreates-gateway-pair.md` (`platform-dev`)

**검토**(PR 61, 커밋 a60358c): 셋 모두 "수정 필요"였다. `infra/README.md`가 `git checkout` 뒤에도 막힌다고 적은 것과, 표준 명령 `make up`이 남겨 둔 틈을 만드는 것이 빠진 것이다. 둘을 고치고 제안도 모두 반영했다.

**검증**: `make check`의 단계(키트 구조 검사, 린트, 형식, 타입, 계약 검사, 패키지 검사, 시험)가 통과했다. 시험은 1092개 통과, 1개 건너뜀이다. 코드를 고치지 않아 `make check-integration`은 돌리지 않았고 CI의 결과로 본다.
