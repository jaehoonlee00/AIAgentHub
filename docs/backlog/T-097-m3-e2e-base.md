---
id: T-097
title: M3 종단 시험의 기반
role: qa-engineer
status: done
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

**만든 것.** 뒤의 세 작업(T-098, T-099, T-100)은 `evals/README.md`의 "M3에서 더한 것" 표부터 읽으면 된다.

- `aiagenthub_evals.approvals`: `ApprovalDesk`가 승인 창구를 승인권자의 이름으로 부른다(목록, 하나, 승인, 거절). `command()`는 승인권자의 명령(`python -m aiagenthub_approvals.cli`)을 그대로 부른다. `read_approval_records`는 승인 창구의 기록을 계약의 스키마에 비추어 읽는다.
- `aiagenthub_evals.transfer_trail`: `trail_of`가 신청 줄 하나에 감사 기록, 판정 기록, 승인 창구의 기록, 스팬을 잇는다. 신청 줄의 `call_id`와 신청 번호, `decision_id`로 잇고, `Trail.problems()`가 이어지지 않거나 어긋난 곳(건수, 신원, 입력, 접수 키, 계약의 판, 결정한 사람, 상태와 반영)을 글로 알린다. 계약이 약속한 명령 `python -m aiagenthub_evals.transfer_trail <신청 번호>`도 이것이다.
- `aiagenthub_evals.ledger`: 원장의 칸(편성, 집행, 약정, 가용 잔액)과 신청 줄, 전용의 줄을 저장소에서 바로 읽는 문장. 조회 도구와 따로 계산한다.
- `aiagenthub_evals.scenarios_m3`: T1~T4, 사람, 4.6절의 정답 값(`INITIAL`, `AFTER_T1`, 두 번 실행된 틀린 값 `TWICE_T1`), 시연의 질문과 대본, 하네스가 막는 응답의 대본(전용 신청 둘, 도구 호출 150개, 승인을 뜻하는 도구 이름 셋).
- `evals/e2e/conftest.py`의 `stack`: `desk`, `cell`, `metric`, `transfer_requests`, `transfer_request`, `executions`, `reset_ledger`, `trail`, `approval_records`, `kill_service`, `wait_for_event`, `pause_writer`, `resume_writer`, `block_records`, `unblock_records`. `request_transfer`와 `call_tool`에 접수 키를 고정하는 `step_id`를 더했다.
- `evals/README.md`: 단계 1의 기준 22개의 자리(표)와 도구의 설명. `evals/tests/test_definitions.py`가 T-098과 T-099가 끝날 때 자리에 파일이 있는지 본다. 파일 이름은 `evals/e2e/control/test_ac_m3_<번호>_*.py`, `evals/e2e/once/test_ac_m3_<번호>_*.py`다.

**"참고"를 하나씩 확인한 것.**

- T-095가 알린 것: `RESTORED`에 실행 서비스와 승인 창구를, `READERS`와 `context_versions()`에 실행 서비스를 더했다. `postgres`를 다시 띄우면 실행 서비스도 다시 띄운다. 실행 서비스의 멈춤 설정은 시험이 끝나면 처음 값으로 되돌아간다. 실행 서비스도 `context.loaded`를 남겨 패키지를 고친 판을 읽었는지 넷 모두에서 본다.
- T-091이 알린 것: 접수 키는 `step_id`로 고정한다(위). 시험 사이에 남는 신청 줄은 이제 지워진다. 앞의 시험에서 접수 도구가 호출을 받았으면 다음 시험이 시작할 때 원장을 되돌린다(`aiagenthub_db.reset_transfers`). 시험마다 DB를 읽지 않으려고 이미 읽던 원장 MCP 서버의 로그로 가린다. `evals/e2e/contract/`의 `ledger_is_untouched`는 시험 하나 안에서 앞뒤를 견주므로 그대로 통과한다.
- T-092가 알린 것: 명령의 꼴과 끝나는 값, 기록의 줄 나눔대로 만들었고 종단에서 돌려 보았다.
- `RawCall`에 `text`를 더했다. `Judged.denied_by_policy`가 글 그대로 보낸 호출에도 듣는다.
- `RATE_LIMITED`의 주석: agentgateway 1.8.1의 소스를 읽어 까닭을 확인하고 주석을 고쳤다. 돌려 보지는 않았다. 계약의 같은 줄은 남의 경로라 `docs/backlog/inbox/T-097-rate-limit-record-reason.md`로 제안했다.
- 서비스의 시험 디렉터리에 있는 가짜 OPA와 가짜 실행 서비스: 쓰지 않았다. 종단 시험은 진짜 둘을 띄운다. 옮기자는 제안은 내지 않는다.
- "종단 시험의 구성과 `scripts/e2e.sh`에 새 컨테이너 셋": T-095가 구성(`infra/compose.e2e.yaml`)에 이미 넣었다. 두 파일은 고치지 않았다. 승인 창구의 포트(18010)는 `conftest.py`가 정해서 준다.

**정한 것.**

- 원장의 값은 도구가 아니라 SQL로 읽는다(`cell`). 판정을 저장소의 값으로 하려는 것이고, 도구 호출의 수와 감사 기록을 세는 시험을 흔들지 않는다. 여러 칸의 합(영업본부 19,150,000)만 시맨틱 조회 도구로 읽는다(`metric`). 본부의 조직과 비목의 묶음을 시험에 다시 적지 않으려는 것이다.
- 기록을 못 쓰게 하는 방법은 T-092가 알린 대로다. 기록 파일을 옆으로 옮기고 같은 이름의 디렉터리를 만든다. 검사 서비스의 판정 기록에도 같은 방법이 듣는 것을 종단에서 보았다(`contract_unchecked record_failed`).
- `Trail.problems()`는 스팬을 보지 않는다. 직접 보낸 신청에는 스팬이 없기 때문이다. 대화로 낸 신청의 시험이 `trail.spans`로 본다.
- 응답을 받기 전에 부른 쪽이 죽은 접수의 감사 기록(`unknown`)은 어긋난 것으로 치지 않는다(AC-M3-10의 경우). 거부와 실패만 어긋난 것이다.

**검증.**

- `make check`: 결과 통과. 요약 줄은 PR 설명과 마지막 보고에 적는다(`main`을 맞춘 커밋의 것).
- `make e2e`: 109개 통과, 16분 22초(클라우드 세션. `main` fce2c8d 위). 그 뒤 더한 `step_id`의 시험이 든 `evals/e2e/base/test_m3_tools.py`를 두 번 이어 돌려 두 번 모두 6개 통과.
- 기반의 시험(`test_transfer_is_requested_approved_answered_and_traced`): `fin-kim`의 세션에서 조회와 T1의 신청을 보내면 신청 1건이 승인 대기이고 실행 횟수 0, 세 칸이 처음 값이다. `lead-park`이 승인하면 실행 횟수 1, 영업2팀 5,500,000 / 3,400,000, 영업3팀 4,500,000 / 0, 영업본부의 합 19,150,000이다. 같은 세션의 결과 질문에서 모델이 받은 도구 결과에 `executed`와 가용 잔액 0이 있다. 신청 번호로 신청 줄, 감사 기록, 판정 기록(정책 허용, 검사할 때의 잔액 3,900,000), 승인 창구의 기록 둘이 이어지고 스팬의 `trace_id`가 감사 기록과 같다.
- 실제 모델은 부르지 않았다. 쓴 비용이 없다.

**가정한 것과 확인하지 못한 것.**

- 실행 서비스를 죽이는 시험은 `before_commit` 하나만 돌려 보았다. `before_execute`와 `after_commit`, 하네스를 접수 호출 가운데서 죽이는 것은 도우미만 두었고 T-099가 돌린다.
- 기록을 막아 둔 채로 그 서비스를 멈추거나 죽이면 시험 뒤의 되돌리기가 서비스를 띄우지 못할 수 있다. 도우미의 설명에 적었다. 그런 시험이 필요해지면 되돌리기를 고친다.
- `make e2e`가 16분을 넘었다. CI의 종단 시험 제한은 30분이다. T-098과 T-099가 시험을 스물쯤 더하면 가까워진다. 넘으면 디렉터리로 나눠 돌리게 CI를 고쳐야 한다(`.github/`는 이 작업의 경로가 아니다).
- 정책의 자료에 없는 이름으로 `ghost-nam`을 두었다. 자료에 그 이름이 생기면 `evals/tests/test_scenarios_m3.py`가 알린다.

**새로 생긴 일.** `docs/backlog/inbox/T-097-rate-limit-record-reason.md`(계약의 한 줄을 확인한 대로 고치기. architect).


**검토 뒤에 고친 것** (커밋 1eafd5a의 검토는 둘 다 "병합 가능"이었고, 막지 않는 제안을 뒤의 작업을 위해 반영했다)

- `Trail.problems()`가 결과의 줄도 본다. 결과의 줄이 시도의 줄이나 신청 줄과 다른 말을 하는 것(실행됐다는데 신청 줄은 아니다, 받아들인 결정인데 충돌이라고 적혔다, 정책이 허용하지 않은 시도에 결과가 달렸다), 승인 대기인 신청 줄에 적힌 결정, 신청한 사람의 결정을 알린다. `unknown`과 `pending`, 승인만 적힌 뒤 실행이 끝난 것(`approved`)은 맞는 것으로 본다. 권한의 판정이 옳았는지와 원장의 값은 여전히 보지 않는다. 시험이 직접 단언한다.
- `wait_for_event`에 `after=`를 더했다. 죽였다 같은 컨테이너로 띄우면 죽기 전의 줄이 로그에 남아, 같은 이벤트를 다시 기다리면 옛 줄을 바로 받는다. 기반 시험이 이 꼴을 한 번 쓴다.
- `unblock_records`는 그사이 생긴 파일을 덮지 않고 실패한다. 요청이 도는 동안 막거나 풀지 않는다는 조건을 적었다.
- `transfer_trail` 명령은 찍는 글의 보이지 않는 글자를 풀어 적고, 신청 번호의 꼴과 돌아온 신청의 번호를 확인한다.
- `evals/README.md`에 되돌리기가 가리는 것("실행되지 않아야 한다"는 30초를 넘겨 기다린 뒤 그 시험 안에서 단언), AC-M3-22의 자리가 빠뜨림을 가리지 못한다는 것을 적었다.
- 재검토(커밋 54b98d0, 둘 다 "병합 가능")가 찾은 거짓 경보 하나를 고쳤다. 반대로 끝난 신청의 결정이 실행 서비스에 닿지 못하면 앞서 읽은 상태가 충돌 없이 적히는데(계약의 표), 이것을 어긋났다고 알렸다. 결정과 상태의 견줌은 받아들인 결정의 결과에만 건다. 결과 줄 안의 모순(`executed`인데 반영되지 않음)과 같은 `decision_id`의 시도 두 줄도 알린다.
