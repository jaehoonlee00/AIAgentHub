# 게이트웨이에 검사를 건 뒤에 남은 것

- 제안한 작업: T-045
- 필요한 역할: qa-engineer (T-047, T-049), architect (감사 기록 스키마, 문서), platform-dev (`scripts/`)
- 고칠 경로: evals/, contracts/gateway/audit-record.schema.json, contracts/README.md, scripts/tests/test_env_example.py, docs/03-workflow.md, docs/architecture/m2.md, docs/decisions/ADR-T034-03-contract-check-at-gateway.md, services/harness/tests/conftest.py, infra/

## 무엇이 왜 필요한가

T-045가 검사 서비스를 게이트웨이에 붙이면서 `owns` 밖에서 본 것이다. 확인한 동작은 `contracts/gateway/README.md`의 "게이트웨이를 붙여 확인한 것"에 있다.

T-047, T-049가 할 것:

- `evals/src/aiagenthub_evals/audit.py`의 `judge`는 검사가 막은 호출(`error`가 `mcp: mcpGuardrails rejected:`로 시작)을 "허용, 실패"로 읽는다. 계약의 "읽기" 표 둘째 줄을 넣는다. **T-047이 했다.**
- `evals/e2e/conftest.py`의 `restore`는 `gateway`, `expense-ledger`, `runtime`만 다시 띄운다. `contract-check`를 멈추거나 패키지와 설정을 바꿔 다시 띄우는 시험을 넣으면 `contract-check`도 되돌려야 한다. 게이트웨이의 설정을 바꾸는 시험은 `gateway`와 `contract-check`를 함께 다시 띄운다. T-045는 이 파일을 고치지 않았고, 지금의 M1 종단 시험 26개는 고치지 않아도 통과한다. **T-047이 `contract-check`까지 되돌리게 했다.** 게이트웨이의 설정을 바꾸는 도구는 쓰는 작업이 없어 만들지 않았다.
- 검사 서비스가 내려간 동안 하네스를 거친 호출이 `call_failed`로 끝나는 것은 손으로 한 번 확인했다. 자동 시험이 없다. **T-047이 `evals/e2e/base/`에 넣었다.**
- 하네스에서 진짜 게이트웨이와 원장 MCP 서버를 거친 `query_budget_metric`은 정의를 임시로 고쳐 한 번 확인했다. 자동 시험은 T-046 뒤에 넣는다. **T-047이 정의의 사본을 고쳐 `evals/e2e/base/`에 넣었다.** 저장소의 정의로 도는 것은 T-048이 본다.
- 판정 기록은 `contract-check` 컨테이너의 `/var/log/contract-check/decisions.jsonl`에 있다. 볼륨은 그 컨테이너에만 붙는다. 읽을 때는 감사 기록처럼 `docker compose cp`를 쓴다. **T-047이 `stack.decisions()`로 만들었다.**

architect가 볼 것:

- `X-Tool-Call-Id` 헤더가 둘이면 감사 기록의 `audit.call_id`가 글자열이 아니라 목록이다. 호출은 `require`가 거부하지만 기록은 `audit-record.schema.json`과 맞지 않고, `evals`의 `read_audit`은 그런 줄에서 `ValueError`를 낸다. M1부터 있던 틈이다. 스키마를 넓힐지 읽는 쪽이 견딜지 정한다.
- `contracts/pending/`은 비어서 지웠다. `docs/03-workflow.md` 35줄, `docs/architecture/m2.md` 9절과 10절, `docs/decisions/ADR-T034-05-pending-contracts.md`, `services/harness/tests/conftest.py` 81줄에 그 경로가 남아 있다. ADR과 설계 문서는 그때의 기록이라 그대로 둘 수 있고, 하네스 시험의 81줄은 없는 디렉터리를 건너뛰므로 동작에는 지장이 없다.
- `contracts/README.md`의 8줄과 27줄도 `pending/`을 가리킨다(PR 59의 설계 검토). 지금 쓰는 문서라 고쳐야 한다.
- `docs/architecture/m2.md` 169줄은 `contracts/gateway/README.md`의 절 "설정에서 바뀌는 것"을 가리키는데, 그 절은 "설정 검사가 검사에 관해 보는 것"으로 바뀌었다.
- `docs/architecture/m2.md` 192줄과 ADR-T034-03 40줄의 호출 수 식은 검사 서비스의 조회가 원장 MCP 서버에 한 번 더 닿는 것을 빼고 적혀 있다(종단 시험의 기대값은 `request_budget_transfer` 1, `query_budget_metric` 1이다).
- 설정 파일을 바꿔치기한 뒤 게이트웨이만 다시 만들면 검사 서비스가 옛 규칙으로 답한다(`contracts/gateway/README.md`의 "남는 틈"). 지금은 "둘을 함께 다시 띄운다"는 운영 규칙이 막는다. 구조로 닫으려면 파일 하나가 아니라 디렉터리를 붙이거나(둘이 같은 새 파일을 본다), 설정을 이미지에 넣는다. 폐쇄망 배치의 설정 변경 절차와 함께 정한다. 컨테이너를 다시 만들지 않고 다시 시작만(`docker restart`) 해도 붙인 파일이 새 것으로 바뀌는지는 확인하지 않았다.
- PR 59 재검토의 제안: 검사 서비스가 물음마다 설정 파일을 견주게 된 것은 `docs/architecture/m2.md` 139줄("운영 절차로 막는다")과 206줄("규칙이 같은지의 실행 중 확인"을 생략)을 뒤집는다. 두 줄을 맞추고, 버린 대안(검사 서비스가 바뀐 규칙을 다시 읽기, 디렉터리 붙이기, 설정을 이미지에 넣기)을 짧은 ADR(ADR-T045-01)로 남긴다.
- `contracts/tools/README.md`의 공통 규칙과 ADR-T059-01이 "같은 키가 두 번 든 입력의 전제는 확인하지 않았다"고 적는데, `services/gateway/tests/test_gateway.py`의 `test_check_and_ledger_see_the_same_arguments`가 agentgateway 1.8.1에서 두 값이 다른 겹친 키로 확인했다(가짜 검사 서비스, 인자의 키). 그 글이 `contracts/gateway/README.md`의 표를 가리키게 하고, T-049에는 진짜 검사 서비스를 붙인 종단 확인만 남긴다.
- `contracts/common.md`의 `CONTRACT_CHECK_GATEWAY_CONFIG` 설명에 "물음마다 시작할 때 읽은 것과 같은지 본다"가 없다.
- `docs/backlog/inbox/T-044-contract-check-followups.md`에서 T-045가 한 것: "계약에 적을 것" 넷을 `contracts/gateway/README.md`와 `contract-decision.schema.json`에 적었다. "T-045가 확인할 것" 다섯을 확인해 같은 문서에 적었다. `mcp.targets[].policies`는 검사 서비스도 시작할 때 보게 했다. 남은 것은 T-047, T-049에 알릴 `request_budget_transfer`의 `inputSchema` 밖 항목과, `httpx`/`httpx2` 의존성(`uv.lock`)이다.

platform-dev가 볼 것:

- `scripts/tests/test_env_example.py`의 `test_every_variable_in_the_contract_is_listed`는 `contracts/common.md`의 첫 표만 읽는다. M2 표의 변수(`CONTRACT_*` 등)가 `.env.example`에서 빠져도 잡지 못한다(PR 48의 제안). T-045는 `.env.example`에 세 변수를 주석으로 넣었다.

## 이것이 없으면

막히는 작업은 없다. 첫 항목이 없으면 계약의 거부를 "허용, 실패"로 읽는 종단 시험이 생긴다.
