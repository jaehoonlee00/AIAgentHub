# PR 107(정책 검사의 남은 빈틈)의 검토가 남긴 작은 것 넷

- 제안한 작업: T-113 (PR 107의 세 검토가 막지 않는 제안으로 남겼다. 병합 뒤라 T-095가 적는다)
- 필요한 역할: qa-engineer(종단 시험), backend-dev(하네스의 시험), platform-dev(정책 검사), architect(하네스의 계약)
- 고칠 경로: evals/e2e/contract/, services/harness/tests/, scripts/, contracts/harness/README.md

## 무엇이 왜 필요한가

원문은 PR 107의 댓글에 있다.

- `evals/e2e/contract/test_contract_check_edges.py`의 `test_amount_is_judged_as_the_gateway_passes_it_on`: 주석은 접수 도구가 받은 값도 한도의 정수라고 하지만 단언은 감사 기록의 `amount`와 `status`뿐이다. `sent.result["structuredContent"]["amount"] == PER_REQUEST_LIMIT`를 더하면 "판정한 값과 접수된 값이 같다"가 시험에 박힌다. 지금 값이 맞는 것은 `security-reviewer`가 임시 단언으로 확인했다.
- `services/harness/tests/test_writes.py`의 `test_other_rpc_errors_are_not_denials`: 매개변수에 `rate limit exceeded (…)` 한 줄이 없다. JSON-RPC 오류로 온 이 낱말이 "접수되지 않았다"로 바뀌지 않는 것은 지금 맞게 돌지만 시험으로 박혀 있지 않다.
- `scripts/check_policy.py`의 검사 7: 객체가 아닌 `package.yaml`을 말없이 건너뛴다. 읽지 못한 것은 통과시키지 않는다는 이 파일의 원칙에 맞추려면 오류로 적는다.
- `contracts/harness/README.md`의 "접수 도구의 `isError`는 접수되지 않은 것": 정확하지 않다. 원장 MCP 서버는 줄을 넣는 문장을 보낸 뒤 끊기면 `isError`로 "알 수 없다"는 글을 준다(`server.py`의 `UNKNOWN`). "원장 MCP 서버의 `isError` 글은 표의 낱말을 쓰지 않는다"에만 기대게 고친다.

## 이것이 없으면

막히는 작업은 없다. 지금 뚫리는 길도 없다. 객체가 아닌 `package.yaml`로는 검사 서비스가 뜨지 않고, 원장 MCP 서버의 글에는 표의 낱말이 없어 틀린 문구가 나가지 않는다. 나중에 코드가 바뀔 때 시험이 알려 주지 못한다.
