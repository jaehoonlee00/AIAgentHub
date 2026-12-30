# 승인 창구의 작은 보강과 시험, 조회의 404, m3.md 6절의 글

- 제안한 작업: T-093 (PR 102의 검토에서 막지 않는 제안으로 남은 것을 모았다. PR 105의 재검토에서 나온 셋은 T-090이 더했다)
- 필요한 역할: backend-dev(승인 창구), architect(m3.md와 조회의 답)
- 고칠 경로: services/approvals/, services/mcp-servers/expense-ledger/(실행 서비스), contracts/approvals/, docs/architecture/m3.md

## 무엇이 왜 필요한가

PR 102(T-092, 승인 창구)의 세 검토가 병합을 막지 않는 제안으로 남긴 것 가운데 T-093이 고치지 않은 것이다. T-093은 계약의 글 가운데 실행 서비스와 닿는 것만 고쳤다(`writer.openapi.yaml`의 503 보장, 답 읽는 표의 409/403 칸, `contract_package`의 `maxLength`, 명령의 종료 코드, `contracts/common.md`의 시간 제한 표). 아래는 승인 창구의 코드와 설계 문서에 닿아 따로 남긴다.

**승인 창구의 시험** (code-reviewer)

- 결정에서 실행 서비스에 연결하지 못한 경우(503 `ledger_unavailable`, `result`는 앞서 읽은 값, `conflict` 없음)를 승인 창구를 거쳐 보는 시험이 없다.
- 거절의 200이 `rejected`가 아닌 답을 받았을 때 `execution_unknown`이 되는지 보는 시험이 없다.
- `decision_body_fits`를 `writer.openapi.yaml`의 `Decision` 스키마에 직접 견주면 계약이 바뀔 때 함께 깨진다.

**승인 창구의 작은 보강** (security-reviewer, architect)

- 명령(`cli.py`)의 `--json` 출력이 저장된 사유의 Cf 글자를 그대로 찍는다. `ensure_ascii=True`면 닫힌다.
- 명령이 `request_id`를 거르지 않고 경로에 붙인다.
- `%2F`로 적은 경로도 승인 경로로 풀린다. 통제는 똑같이 지나므로 구멍은 아니다. 앞에 경로로 거르는 프록시를 두게 되면 그 규칙이 이 표기도 보아야 한다.
- 거절 본문의 중복 키는 마지막 값으로 받는다. 실행 서비스도 같다.
- 받는 본문을 읽는 시간에 제한이 없고, OPA와 실행 서비스의 답을 크기 상한 없이 읽으며, `fsync`가 이벤트 루프에서 돈다. 고치지 않으면 README에 생략으로 적는다.
- 저장된 사유에 짝 없는 서러게이트가 든 답은 `_stored`가 받고 `JSONResponse`에서 500이 된다. PostgreSQL이 그런 글을 저장하지 못해 진짜 실행 서비스에서는 나지 않는다. 실행 서비스는 그런 사유를 400으로 거절한다(T-093의 시험에 있다).
- `Problem.reason`의 설명이 조회의 `not_budget_owner`를 덮지 못한다. 거절 본문이 8KiB를 넘으면 400 `invalid_request`라는 것도 계약에 없다.
- `ledger.py`의 주석 "승인 창구를 부르는 쪽의 20초"는 `contracts/common.md`가 25초로 바뀌었으므로 함께 고친다(T-093이 표를 고쳤다).

**실행 서비스의 작은 보강** (PR 105의 재검토. `services/mcp-servers/expense-ledger/`)

- `writer/store.py`의 `_record`는 커밋의 성패를 모를 때 다시 읽은 신청의 `decision_id`만 보고 이 호출이 적은 것으로 친다. 같은 `decision_id`로 같은 신청에 승인과 거절을 함께 보낸 호출자가 있으면 승인 호출이 `writer.approved` 로그를 남긴 뒤 409로 답할 수 있다. 다시 읽은 `status`가 그 단계의 것인지도 함께 보면 닫힌다. 승인 창구는 결정마다 새 값을 만들어 이 길에 닿지 않고, 신청의 상태와 원장, 답의 코드는 틀려지지 않는다(security-reviewer).
- `tests/test_writer_units.py`의 시작 실패 시험은 기준 지표의 조항이 없는 경우만 본다. 조항이 둘인 경우를 더하면 `contracts/common.md`의 "정확히 하나"가 모두 시험에 묶인다(architect).
- `writer.resume_failed`는 `logger.exception`이라 예외의 글까지 실린다. 결정한 사람이나 사유가 실릴 자리는 찾지 못했지만 `error_type`만 남기는 쪽이 계약과 더 가깝다(architect).

**정할 것** (security-reviewer. architect가 정한다)

- 책임지는 부서가 있는 사람은 조회(`GET`)에서 남의 부서 신청 번호(403)와 없는 번호(404)를 구별할 수 있다. 번호가 난수(32^8)라 훑기는 현실적이지 않다. 남의 부서 신청에도 404로 답하면 닫힌다. 그대로 두려면 `docs/architecture/m3.md` 6절의 "남는 위험"이나 계약에 한 줄 적는다.

**설계 문서의 글** (architect)

- `docs/architecture/m3.md` 6절의 "거절 사유가 모델에게 간다" 줄: 유니코드 범주 Cf와 Cs는 승인 창구만 거르고, 실행 서비스를 직접 부를 수 있는 쪽(네트워크 `approval`)은 그런 글자가 든 사유를 저장할 수 있다는 것을 적는다. 계약(`contracts/approvals/README.md`의 "거절 사유")에는 이미 있다.

- `docs/architecture/m3.md` 4절의 "실행 서비스" 줄: 뜨지 않는 때에 "전용 신청 도구의 계약에 기준 지표의 조항이 하나가 아니다"를, 떠 있지만 못 하는 때에 "커밋의 성패를 모르면 500 `internal_error`"를 더한다. `contracts/common.md`의 오류 코드 표의 `ledger_unavailable` 줄도 같은 것을 가리키게 한다(T-093의 `architect` 검토).
- `docs/architecture/m3.md` 6절의 "남는 위험": 실행 서비스도 `Host` 헤더를 보지 않고 본문을 읽는 시간에 제한이 없다. 닿는 쪽이 네트워크 `approval`의 승인 창구뿐이라 받아들였다. 호스트의 루프백에 직접 띄우는 일이 생기면 다시 본다(T-093의 `security-reviewer` 검토. `Content-Type`은 `application/json`만 받게 고쳤다).

## 이것이 없으면

막히는 작업은 없다. M3 단계 1의 수용 기준은 이것 없이 채워진다. 단계 2의 계약(T-104)이 승인 창구의 인증을 바꿀 때 조회의 404와 `Host` 헤더(아래)를 함께 보면 한 번에 끝난다.

## 함께 볼 것

- 승인 창구가 `Host` 헤더를 보지 않는 것(DNS 리바인딩)은 T-104의 "참고"에 적었다.
- 실행 서비스(T-093)에서 생긴 것: 멈출 때 하던 일을 20초까지 기다리므로 구성(T-095)은 컨테이너를 멈출 때 25초 넘게 기다려야 한다. T-095의 "참고"에 적었다.
