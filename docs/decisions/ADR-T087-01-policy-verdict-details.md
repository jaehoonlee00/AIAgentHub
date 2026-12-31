# ADR-T087-01: 정책이 모르는 사용자와 빠진 값은 사유를 가르지 않고 not_permitted로 답한다

- 상태: 확정
- 날짜: 2026-12-30
- 결정자: architect
- 수준: L1

## 맥락

`contracts/policy/README.md`의 "규칙"은 사유를 정하는 차례를 적었지만, 글이 겹치거나 비어 있는 곳이 있었다. 자료에 없는 사용자가 `not_requester`인지 `not_permitted`인지, 승인에서 금액을 보는지, 목록을 모르는 사용자가 물으면 무엇인지다. 검사 서비스(T-094)와 승인 창구(T-092)가 이 사유를 기록과 오류에 옮겨 적으므로 한 가지로 정해 둔다.

## 결정

1. **아는 사용자에게만 구체적인 사유를 준다.** 자료에 있는데 역할이 없는 사람의 신청은 `not_requester`, 책임지는 부서가 없는 사람의 승인과 목록은 `not_budget_owner`다. 자료에 없는 이름은 셋 다 `not_permitted`다. `identity_source: token`에서는 토큰이 사용자를 이미 증명했으므로 이름이 있으면 아는 사용자다. 물음에 `subject.roles`나 `subject.owns`가 실리지 않았으면 빈 목록으로 읽어, 신청은 `not_requester`, 승인과 목록은 `not_budget_owner`다. 운영자가 재개해 역할 없이 나간 신청이 `not_requester`라는 ADR-T083-08의 결정 5와 T-106의 완료 기준이 그대로 선다. 실린 값이 목록이 아니면 `not_permitted`다. `subject.id`가 글이 아니거나 빈 글이면 어느 쪽 자료에서든 `not_permitted`다.
2. **물음의 `rule`이 경로의 규칙과 다르면 `not_permitted`다.**
3. **금액은 값이 1 이상의 정수인 수여야 한다.** `500000.0`은 받는다. 승인과 거절에서도 저장된 신청의 금액이 그렇지 않으면 `not_permitted`다(`input.schema.json`의 `amount` 설명). 승인에서 한도는 다시 보지 않는다.
4. **승인에서 사유의 차례는 `not_budget_owner`, `self_approval`, `not_permitted`다.** 책임자가 아닌 사람의 자기 신청은 `not_budget_owner`다. `action`이 `approve`나 `reject`가 아니면 허용하지 않는다. 사유는 같은 차례로 정해지므로, 남의 신청을 보는 책임자면 `not_permitted`다.
5. **자료가 틀렸으면 허용하지 않는다.** 한도가 1 이상의 정수가 아니거나, `token`인데 `users`가 남아 있거나, `identity_source`가 모르는 값이면 모두 거부다. `make check`가 먼저 잡지만 Rego도 스스로 본다.
6. **질의 인자가 붙은 요청은 열어 둔 경로여도 401이다.** `?explain=full`은 판정에 쓰인 자료를 답에 싣는다.
7. **자료를 읽지 못한 OPA의 답에는 `data_version`이 없다.** 기본값 `{"allow": false, "reason": "not_permitted"}`가 그대로 오고, `result.schema.json`에 맞지 않으므로 묻는 쪽은 `policy_invalid`로 읽는다.

## 버린 대안

- **모르는 사용자의 신청을 `not_requester`로.** 계약의 "자료에 없는 사용자는 기본값으로 온다"와 어긋난다. 이름이 자료에 있는지를 사유로 알 수 있게 되지만, 물을 수 있는 것은 OPA와 네트워크를 함께 쓰는 두 서비스(`policy`의 검사 서비스, `policy-approval`의 승인 창구. ADR-T095-01이 네트워크를 둘로 갈랐다)뿐이고 계약이 이미 받아들인 것이다(ADR-T083-05의 "받아들인 것").
- **승인에서 한도를 다시 보기.** 접수한 뒤 한도를 낮추면 기다리던 신청을 아무도 승인하지 못하게 된다. PRD의 규칙 2는 신청의 규칙이다.
- **기본값에 `data_version`을 넣기.** Rego의 기본값은 계산한 값을 담지 못한다. 판이 없는 답을 형식 오류로 읽게 하는 쪽이 자료 없는 OPA를 더 일찍 드러낸다.

## 따를 것

- 묻는 쪽은 사유를 그대로 옮겨 적는다. 사유로 사용자가 있는지를 미루어 다른 동작을 하지 않는다.
- 묻는 쪽은 주소에 질의 인자를 붙이지 않는다.
- 시험은 `packages/policy/tests/`에 있다. Rego의 시험에서 `규칙 with input as 물음 == 기대`는 언제나 통과하므로 판정을 먼저 변수에 받는다.
- OPA에는 `transfer.rego`, `authz.rego`, `data` 셋만 넘긴다(`contracts/policy/README.md`의 "OPA를 띄우는 방법").
- 자기 승인은 `subject.id`와 `requested_by`를 글자 그대로 견준다. 단계 2에서 두 값이 같은 클레임에서 같은 글자로 오게 하는 것은 T-106이 확인한다.
