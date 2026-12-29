---
id: T-044
title: 행동 계약의 검사 서비스
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-036, T-041]
owns: [services/gateway/contract-check/]
---

## 목표

게이트웨이가 도구 호출마다 묻는 검사 서비스 `aiagenthub_contract_check`를 만든다. 게이트웨이와 원장 MCP 서버 없이 따로 시험되므로 T-042를 기다리지 않는다. 게이트웨이에 붙이는 것은 T-045다. 설계는 `docs/architecture/m2.md` 2~4절과 6절, 약속은 `contracts/gateway/README.md`의 "행동 계약의 검사"와 "읽기", `contracts/gateway/contract-decision.schema.json`, `contracts/context/`다.

## 산출물

- gRPC 서버(`python -m aiagenthub_contract_check`). 시작할 때 패키지를 모두 읽어 검사하고 게이트웨이의 설정 파일에서 `allow` 규칙을 읽는다. 실패하면 계약의 로그를 남기고 뜨지 않는다.
- 판정: 계약이 없는 도구, 신원이 빠진 호출, 그 에이전트에게 허용되지 않은 호출은 계산하지 않고 통과로 답한다. 그 밖에는 조항을 순서대로 보고, 잔액을 보는 조항은 원장 MCP 서버의 `query_budget_metric`에 그 칸 하나의 값을 묻는다.
- 판정 기록(JSON 줄 파일). 쓰지 못하면 실행하지 않는다.
- 시간 제한: 조회 4초, 판정 5초.

## 완료 기준

- gRPC 클라이언트로 `CheckRequest`를 직접 보내고, `contracts/pending/tools/`의 조회 도구를 흉내 내는 MCP 서버를 붙여 아래를 확인한다.
  - AC-M2-10의 (가)~(사)가 계약의 판정과 사유로 끝난다. 별칭만 바꾼 패키지에서는 (라)가 여전히 거부되고, 기준 지표를 바꾼 패키지에서는 통과하며 판이 다르다.
  - 비목에 비목군의 이름을 넣은 신청(AC-M2-10의 (아)), 부서 이름 끝에 공백을 붙인 신청((자)), NFD로 적은 이름이 `not_defined`다.
  - 금액에 `true`, `1.5`, `1e400`, `9007199254740992`, 음수, 문자열을 넣으면 실행되지 않는다.
  - 같은 키가 두 번 든 JSON 입력을 어떤 값으로 읽는지(또는 거부하는지) 시험으로 고정하고 "결과"에 적는다. T-042도 같은 것을 적는다. 둘 가운데 나중에 끝나는 쪽이 앞의 "결과"와 맞추고, 두 서비스가 같은 값으로 읽는지는 T-049가 전체를 띄워 본다.
  - 흉내 내는 서버가 `not_found`, 늦은 답, 오류, 다른 판을 돌려줄 때 각각 계약의 사유(`no_cell`, `lookup_timeout`, `lookup_failed`, `version_mismatch`)로 실행되지 않는다. 판이 다르면서 `not_found`인 때의 순서는 T-037이 정한 대로다(`contracts/gateway/README.md`의 "조항을 보는 방법", ADR-T037-01).
  - 흉내 내는 서버가 물은 칸과 다른 `scope`, 다른 `metric.ref`, `undefined`를 돌려줄 때 계약이 정한 사유(`lookup_failed`, `undefined_name`)로 실행되지 않는다. 실제 원장 MCP 서버로는 이런 결과를 만들 수 없어 종단 시험(T-049)이 볼 수 없으므로 이 단위 시험이 본다. 조회 결과를 물은 것과 견주는 코드를 일부러 망가뜨려 이 시험이 실패하는지 확인하고 "결과"에 적는다. 망가뜨린 것은 커밋하지 않는다.
  - 식별자의 정규식이 기준 설정의 `require`에 글자 그대로 있는지 견준다(`contracts/gateway/README.md`의 "다섯 값의 형식").
  - `cell`의 분기가 형식에는 맞지만 조회 도구의 `year` 범위(2000~2100) 밖인 입력(`1999-Q4`)은 조회가 `isError`로 끝나 `lookup_failed`로 실행되지 않는다.
  - 허용되지 않은 에이전트와 신원이 빠진 호출에서는 흉내 내는 서버가 한 번도 불리지 않고 통과로 답한다.
  - 판정 기록이 스키마에 맞고 `lookups`가 실제로 물은 수와 같다. 기록 파일을 쓸 수 없게 하면 `record_failed`로 실행되지 않는다. 기록과 로그에 잔액의 값이 없다.
  - 패키지 없이, 틀린 패키지로, 읽지 못하는 설정 파일로 각각 뜨지 않는다.
- 조회 한 번에 걸린 시간을 재어 "결과"에 적는다. MCP 세션을 호출마다 새로 열지 열어 둘지 정하고 이유를 적는다(`m2.md` 10절의 확인하지 못한 것).
- `make check`와 `make check-integration`이 통과한다. `security-reviewer`와 `code-reviewer` 검토를 받았다.

## 참고

- 채우는 수용 기준: AC-M2-10.
- `query_budget_metric`을 흉내 내는 서버의 시험 자료는 도구 파일을 경로 하나로 박아 읽지 않는다. `contracts/tools/expense-ledger.json`에 `query_budget_metric`이 있으면 그것을, 없으면 `contracts/pending/tools/`의 것을 읽는다. T-042가 그 파일을 옮기는 때가 이 작업의 앞일 수도 뒤일 수도 있다.
- `undefined_name`은 방어용 사유다. 종단·통합 시험의 기대값이 아니다. 단위 시험은 본다(PR 44의 `architect` 재검토, ADR-T037-01).
- 검사 서비스는 DB의 접속 주소, 서명 키, 모델 키를 받지 않는다. 부르는 쪽을 확인하지 않으므로 네트워크로 막는다. 그 구성은 T-045가 한다.
- `ext_mcp.proto`에서 만든 코드는 T-036이 넣어 둔다. 의존성을 더해야 하면 `uv.lock`을 고치지 않고 `docs/backlog/inbox/`에 제안한다.

## 결과

(끝낼 때 채운다)
