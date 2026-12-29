# ADR-T056-01: 검사 서비스 안의 오류에는 조항 없는 판정 기록을 남긴다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: architect
- 수준: L1

## 맥락

`contracts/gateway/contract-decision.schema.json`에는 `reason: internal_error`인 판정 기록이 있는데, `contracts/gateway/README.md`의 글은 그 기록을 언제 쓰고 `clauses`에 무엇이 드는지 적지 않았다(T-039의 재검토). T-044가 시험을 쓰기 전에 정해야 구현과 종단 시험(T-049), 검증(T-053)이 같은 것을 기대한다.

## 결정

- `contract_unchecked internal_error`는 "판정의 순서" 4번에서 예상하지 못한 오류가 난 때의 답이다. 답하기 전에 판정 기록을 쓴다. `outcome: unchecked`, `reason: internal_error`, 읽어 둔 패키지의 `package`와 `version`, 빈 `clauses`, 그때까지 실제로 물은 수의 `lookups`다. 이 기록을 쓰지 못하면 `record_failed`다.
- 1~3번에서 난 오류는 gRPC 오류로 답한다. 게이트웨이가 `guardrail check failed`로 막는다. 판정 기록은 없다.
- 스키마에는 조건 하나를 더했다. `reason`이 있으면 `outcome`은 `unchecked`이고 `clauses`는 빈 목록이어야 한다. 항목과 형은 그대로다. `reason`의 설명을 고치고 예시 하나를 더했다.

## 버린 대안

- 오류가 나기 전에 본 조항을 `clauses`에 적기: 스키마로는 되지만, 끝까지 보지 못한 판정의 일부를 "통과한 조항"으로 읽게 된다. 거부의 글에도 조항이 없으니 기록도 같게 둔다.
- `lookups`를 0으로 고정하기: `tool.received`의 수를 "허용된 감사 기록 + `lookups`의 합"으로 맞추는 셈(AC-06)이 틀어진다.
- 1~3번의 오류에도 `internal_error`로 답하고 기록 쓰기: 4번에 닿기 전이다. 2번까지는 다섯 값을 아직 보지 못해 스키마에 맞는 기록을 쓸 수 없고, 3번에서는 허용된 에이전트인지 아직 몰라 계약의 판정을 답하면 안 된다. 기록 없는 `internal_error`를 두면 "이 사유에는 늘 판정 기록이 있다"가 깨진다.
- 1~3번의 오류에 통과로 답하기: 오류가 난 호출이 검사 없이 실행될 수 있다.

## 따를 것

- 검사 서비스(T-044): 위 두 경우를 단위 시험으로 본다. 4번의 오류는 조항을 보는 코드가 예외를 내게 해 만들고, 기록이 스키마에 맞고 `clauses`가 비어 있음을 본다. 작업 파일에 더할 것은 `docs/backlog/inbox/T-056-contract-check-internal-error-tests.md`에 제안했다. 이 두 오류에 남길 로그와, 판정 기록을 쓴 뒤 답을 만들다 난 오류의 처리는 계약이 정하지 않았다. T-044가 정해 "결과"에 적는다.
- 종단 시험(T-049)과 검증(T-053): 조항과 판이 함께 남기를 기대하는 것은 조항을 보고 판정 기록을 쓴 호출뿐이다(`docs/architecture/m2.md` 7절의 표). `internal_error`는 실제 구성으로 만들 길이 없어 종단 시험의 기대값이 아니다.
