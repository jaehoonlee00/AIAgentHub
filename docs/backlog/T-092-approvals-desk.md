---
id: T-092
title: 승인 창구
role: backend-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-085, T-087]
owns: [services/approvals/, contracts/approvals/]
---

## 목표

사람이 기다리는 전용 신청을 보고 승인하거나 거절하는 서비스를 만든다(ADR-T083-04). 정책에 묻고, 기록을 실행 앞에 남기고(ADR-T083-07), 실행 서비스를 부른다. DB에 닿지 않는다. 실행 서비스(T-093)를 기다리지 않고 `contracts/approvals/writer.openapi.yaml`을 따르는 가짜로 시험한다.

## 산출물

- `services/approvals/`: `contracts/approvals/openapi.yaml`의 API(목록, 승인, 거절), 단계 1의 인증(`X-User-Id`. 신원을 얻는 곳은 한 곳에 둔다. 단계 2가 바꾼다), OPA에 묻기(`decide`, `list`), 승인 창구의 기록(`attempt`를 쓰고 디스크까지 내린 뒤 실행 서비스를 부르고 `result`를 쓴다), 오류 코드(`contracts/common.md`의 "M3에서 더하는 것").
- 목록을 보는 명령 하나(AC-M3-16의 "명령 하나". 이름은 이 작업이 정하고 README에 적는다. `evals/`가 부른다).
- 거절 사유에서 방향 제어 글자(U+202E)와 폭 없는 글자(유니코드 일반 범주 Cf)를 거른다. 지금의 계약은 제어 문자와 줄 구분 문자만 거른다. 거절 사유는 승인 창구, 실행 서비스, DB 세 곳이 같은 규칙으로 본다고 계약에 적혀 있다(`contracts/approvals/README.md`). Cf 글자는 **승인 창구만** 거른다. 사람의 글이 들어오는 문이 여기 하나이고, DB의 제약을 바꾸면 T-086이 옮긴 표가 다시 바뀐다. 계약에 그렇게 적고 `architect` 검토를 받는다. 검토가 세 곳 모두를 요구하면 실행 서비스와 DB의 몫은 `docs/backlog/inbox/`에 제안한다.
- `contracts/approvals/writer.openapi.yaml`이 `contracts/pending/db/ledger.sql`을 가리킨다. T-086이 그 파일을 제자리로 옮겼으면 가리키는 곳을 고친다.
- 시험용 가짜 OPA와 가짜 실행 서비스(HTTP)는 이 서비스의 시험 디렉터리에 둔다.

## 완료 기준

- 가짜 OPA와 가짜 실행 서비스로: 정책이 거부하면 403 `not_permitted`이고 실행 서비스를 부르지 않는다. OPA가 빈 답, 시간 초과, 연결 실패면 503 `policy_unavailable`이고 부르지 않는다(`allow`가 `true`일 때만 허용). 기록 파일을 못 쓰는 디렉터리에서는 503 `record_failed`이고 부르지 않는다(AC-M3-15의 (나)). 실행 서비스의 답을 받지 못하면 503 `execution_unknown`이다. 도구 토큰(`Authorization: Bearer`)으로 부른 승인은 거부된다(AC-M3-06). 승인 창구가 보여 주는 값은 실행 서비스가 준 값뿐이다.
- 받은 OPA 바이너리와 진짜 정책(`packages/policy/`)을 붙인 `integration` 시험: 사용자 일곱의 `decide`와 `list`가 `docs/prd/prd-m3.md` 4.3절과 같다.
- 시작할 때 기록 파일을 열 수 없거나 필수 설정이 없으면 `config.invalid`로 뜨지 않는다.
- `make check`, `make check-integration`이 통과한다. `security-reviewer`, `code-reviewer` 검토를 받았다. 계약을 고쳤으면 `architect` 검토도 받는다.

## 참고

- 권하는 모델: Fable.
- 채우는 수용 기준: AC-M3-02, 03, 06, 13(`execution_unknown`), 15(나), 16.
- 승인 창구에는 DB의 접속 주소, 서명 키, 모델 키를 주지 않는다. 구성에 넣는 것은 T-095다.
- 진짜 실행 서비스와 붙여 보는 것은 종단 시험(T-098, T-099)이다.
- T-087이 알린 것: 정책의 자료에 없는 이름은 목록(`list`)과 승인(`decide`)에서 `not_budget_owner`가 아니라 `not_permitted`로 답한다. 자료에 있는데 책임지는 부서가 없는 사람만 `not_budget_owner`다(ADR-T087-01). 사유는 받은 대로 옮겨 적는다. 묻는 주소에 질의 인자를 붙이면 OPA가 401로 답한다.
- T-087이 알린 것: `contracts/approvals/approval-record.schema.json`의 예 둘에 든 `data_version`(`303d21cf…`)이 진짜 자료의 판(`b17ab522…`. `contracts/policy/result.schema.json`의 예)과 다르다. 이 디렉터리를 고칠 때 맞춘다.

## 결과

(끝낼 때 채운다)
