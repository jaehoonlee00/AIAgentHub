---
id: T-097
title: M3 종단 시험의 기반
role: qa-engineer
status: todo
phase: 5
milestone: M3
depends_on: [T-095, T-096]
owns: [evals/src/, evals/tests/, evals/e2e/conftest.py, evals/e2e/base/, evals/README.md, infra/compose.e2e.yaml, scripts/e2e.sh]
---

## 목표

M3의 종단 시험 셋(T-098, T-099, T-100)이 함께 쓰는 도구를 만든다. 셋이 서로 기다리지 않고 돌게 하려는 것이다.

## 산출물

- 승인 창구를 승인권자의 신원으로 부르는 도우미(목록, 승인, 거절, 목록을 보는 명령).
- **신청 번호로 기록 넷을 잇는 도우미**(신청 줄, 검사 서비스의 판정 기록, 승인 창구의 기록, 게이트웨이의 감사 기록. `contracts/approvals/README.md`의 "기록을 잇는 방법"). 트레이스의 도구 호출과 공통 식별자로 이어진다.
- 원장의 두 칸과 실행 횟수(전용 줄의 수)를 읽는 도우미. 시험마다 처음의 원장으로 되돌리기.
- 컨테이너를 정해진 때에 죽이고 띄우기, 실행 서비스의 시험용 멈춤 걸기, OPA와 원장의 DB 멈추기, 바꾼 정책 자료의 사본으로 OPA 다시 띄우기(AC-M3-05. T-094가 구성에 길을 두었다), 기록 디렉터리를 못 쓰게 하기.
- 가짜 모델의 M3 대본(조회, 신청, 결과 질문. 전용 신청 둘이 든 응답, 도구 호출 150개가 든 응답, 승인을 뜻하는 도구 이름).
- 종단 시험의 구성과 `scripts/e2e.sh`에 새 컨테이너 셋.

## 완료 기준

- 기반의 시험 하나가 끝까지 돈다: `fin-kim`이 T1을 신청하고 `lead-park`이 승인한 뒤 같은 세션의 결과 질문에서 바뀐 값이 나오고, 신청 번호로 기록 넷이 이어진다.
- 도우미의 단위 시험이 `make check`에서 돈다.
- `make check`, `make e2e`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable. 뒤의 세 작업이 이 도우미의 모양을 따른다.
- 서비스의 시험 디렉터리에 있는 가짜 OPA, 가짜 실행 서비스를 여럿이 쓰게 되면 `evals/`로 옮기자고 `docs/backlog/inbox/`에 제안한다. 여기서 남의 경로를 고치지 않는다.
- PRD의 읽는 법은 T-089가 고친 `docs/prd/prd-m3.md`를 따른다. T-089가 아직이면 `docs/architecture/m3.md` 7절을 따른다.
- T-091이 알린 것: `evals/e2e/conftest.py`의 직접 호출 도우미는 호출마다 새 `X-Tool-Step-Id`를 붙인다. 같은 단계의 재호출을 시험하려면 헤더를 스스로 고정해야 한다. 전용 신청은 이제 `ledger.transfer_requests`에 줄을 남기고 시험 사이에 지워지지 않는다. `evals/e2e/contract/conftest.py`의 `ledger_is_untouched`는 원장의 값과 `ledger.transfers`가 그대로이고 새 신청이 모두 `pending`이며 그 수가 닿은 호출의 수와 같은지를 본다. 승인과 실행을 넣는 시험은 이 확인과 함께 쓰지 못한다.
- T-092가 알린 것: 승인 창구의 명령은 `python -m aiagenthub_approvals.cli [--url 주소] --user <이름> [--json] list|show|approve|reject`다(`contracts/approvals/README.md`의 "승인권자의 명령"). `--json`이면 승인 창구의 답 그대로이고, 거부되면 1로 끝나며 표준 오류에 `code`와 `reason`이 있다. 승인 창구의 기록은 줄마다 ASCII의 JSON이고 `\n`으로만 나뉜다.
- T-095가 알린 것: 종단 시험의 구성에 승인 창구(`approvals`), 실행 서비스(`expense-ledger-writer`), 정책 엔진이 들어 있다. 승인 창구는 루프백의 18010이고 `E2E_APPROVALS_PORT`로 바꾼다. 실행 서비스의 멈춤은 `TEST_WRITER_PAUSE`, `TEST_WRITER_PAUSE_SECONDS`를 주고 다시 만들면 걸린다. 원장은 `migrate` 자리에서 `python -m aiagenthub_db.reset_transfers`로 되돌린다(`run --rm --no-deps -T migrate …`. `make reset-ledger`는 개발용 구성에 듣는다). `evals/e2e/conftest.py`는 T-095가 고치지 않았다. `RESTORED`, `READERS`, `context_versions()`, `_start_database()`에 두 서비스가 없어서, 시험이 이들을 멈추거나 패키지를 고치면 되돌아가지 않는다. 실행 서비스도 패키지를 시작할 때 한 번 읽는다.
- T-095가 알린 것: `infra/tests/test_compose.py`에 하네스의 자리에서 게이트웨이로 T1을 접수하고, 이 컴퓨터에서 승인권자의 명령으로 승인하고, 원장을 되돌리는 시험이 있다(`test_transfer_is_requested_approved_executed_and_reset`). 대화를 거치지 않는다. 대화와 신청 번호로 기록을 잇는 것은 이 작업의 것이다.
- 조정자가 알린 것(T-096의 PR이 옮겨 적었고 확인하지는 않았다): `evals/tests/test_helpers.py`의 `RATE_LIMITED` 주석에 있던 "게이트웨이가 도구를 읽기 전에 센다"는 짐작이다. T-096이 주석을 짐작이라고 고쳤다. 까닭을 확인하면 주석을 맞춘다.
- 조정자가 알린 것(같다): `RawCall`에 `text`가 없어 `Judged.denied_by_policy`가 실패한다.

## 결과

(끝낼 때 채운다)
