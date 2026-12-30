---
id: T-092
title: 승인 창구
role: backend-dev
status: done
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

**만든 것**

- `services/approvals/`: 승인 창구(`python -m aiagenthub_approvals`). `contracts/approvals/openapi.yaml`의 목록, 신청 하나, 승인, 거절. 요청 하나의 순서는 계약의 표 그대로다. 사람(`identity.py` 한 곳), 형식, 신청 읽기, 정책(`decide`, `list`), `attempt`를 쓰고 디스크까지 내리기, 실행 서비스 부르기, `result` 쓰기. DB에 닿지 않고 비밀을 받지 않는다. 사용자, 부서, 한도의 값은 코드에 없다.
- 목록을 보는 명령: `python -m aiagenthub_approvals.cli --user <이름> list`. `show`, `approve`, `reject`도 있다. `--json`이면 승인 창구의 답 그대로 낸다.
- 시험용 가짜 OPA와 가짜 실행 서비스(HTTP): `services/approvals/tests/fakes.py`.
- `contracts/approvals/`를 고쳤다(`architect` 검토 대상).
  - 거절 사유: 승인 창구만 유니코드 범주 Cf(방향 제어 글자, 폭 없는 글자)와 Cs(짝 없는 서러게이트)를 400으로 거른다. 실행 서비스와 DB의 규칙은 그대로다.
  - 기록 파일: "요청마다 다시 열지 않고 이어 쓴다"를 "줄을 쓸 때마다 연다"로 바꿨다. 열어 둔 채로는 디렉터리를 쓸 수 없게 하거나 파일을 지워도 쓰기가 성공해, 이 작업의 완료 기준(못 쓰는 디렉터리에서 503)과 AC-M3-15의 (나)를 채울 수 없다. 검사 서비스의 판정 기록과 같은 방법이다.
  - "실행 서비스의 답을 읽는 방법"을 더했다. 형식에 맞지 않는 답은 읽기에서 `ledger_unavailable`, 결정에서 `execution_unknown`이다. 409, 403, 404, 400과 연결 실패에서 `result`에 적는 상태(결정에 앞서 읽은 값)도 여기 있다.
  - 단계 1은 `Authorization` 헤더가 있는 요청을 `X-User-Id`가 있어도 401로 거부한다. 신청을 읽는 데 3초를 기다린다. 신청 하나의 조회에서 보내는 부서가 내 부서가 아니면 `not_budget_owner`다. 승인권자의 명령.
  - `writer.openapi.yaml`의 `contracts/pending/db/ledger.sql`을 `contracts/db/ledger.sql`로(T-086이 옮겼다). `approval-record.schema.json`의 예의 `data_version`을 진짜 자료의 판(`b17ab522…`)으로.

**검증**

- `make check` 통과(`2059 passed, 2 skipped, 494 deselected`). `make check-integration`의 결과는 PR에 적는다.
- 서비스의 시험 201개(가짜 둘을 HTTP로 붙인다). 완료 기준의 줄마다 시험이 있다. 정책이 거부하면 403 `not_permitted`이고 실행 서비스를 부르지 않는다. OPA의 빈 답, 글자로 온 `allow`, 판 없는 허용, 200이 아닌 답, 1초 넘는 답, 끊김, 닫힌 포트는 모두 503 `policy_unavailable`이고 부르지 않는다. 기록의 디렉터리를 없애거나 `write`, `fsync`가 실패하면 허용이든 거부든 503 `record_failed`이고 부르지 않는다. 실행 서비스의 답을 받지 못하면 503 `execution_unknown`이고 같은 승인을 다시 보내면 한 번 실행된 지금의 상태를 받는다. 도구 토큰으로 부른 승인과 거절은 401이다. 승인 창구의 답은 실행 서비스가 준 JSON과 같다.
- 받은 OPA 1.23.3과 `packages/policy/`를 붙인 `integration` 시험 28개. 사용자 일곱과 정책에 없는 이름의 `decide`(승인과 거절)와 `list`가 PRD 4.3절의 표와 같다. 자기 신청의 승인은 `self_approval`이다.
- 프로세스를 띄운 시험: 필수 설정 셋이 없거나 주소가 틀리면, 기록 파일을 열 수 없으면(없는 디렉터리, 디렉터리, 심볼릭 링크) `config.invalid`로 뜨지 않는다. 부른 쪽이 끊거나 끝내라는 신호가 와도 받은 승인은 `result`까지 적는다.
- 코드를 일부러 약하게 고친 사본 아홉(참 같은 값의 `allow`, 받지 못한 판정을 지나치기, 기록 실패를 지나치기, `fsync` 빼기, Cf 받기, `Authorization` 무시, `execution_unknown`을 `ledger_unavailable`로, 신청 하나의 부서 확인 빼기, 정책에 넣는 신청자 바꾸기)에서 시험이 실패하는 것을 보았다. `fsync`를 뺀 사본은 처음에 통과해서 시험을 더했다.
- 실제 모델은 부르지 않았다.

**가정한 것과 확인하지 못한 것**

- 진짜 실행 서비스(T-093)와 붙여 보지 않았다. 가짜는 `writer.openapi.yaml`을 읽고 만든 것이다. T-093의 "참고"에 승인 창구가 기대하는 답의 모양을 적었다. 종단 시험(T-098, T-099)이 붙여 본다.
- Docker의 구성(네트워크, 볼륨)에서 띄워 보지 않았다. T-095의 일이다.
- 409에서 `result`의 상태는 결정에 앞서 읽은 값이다. 읽기와 결정 사이에 다른 결정이 끼어들었으면 그 앞의 값이 적힌다. `conflict`가 그것을 알린다. 계약에 적었다.
- 거르는 글자의 범주는 파이썬 3.13의 유니코드 자료로 가린다. 한글 채움 문자(U+3164)처럼 범주가 글자인 보이지 않는 글자는 지난다. 계약에 적었다.
- 승인 창구에 `/healthz`는 없다. 계약에 없어서 넣지 않았다.

**새로 생긴 일**

- inbox 제안은 없다. 받을 작업 파일의 "참고"에 직접 적었다. T-093(승인 창구가 기대하는 답의 모양), T-095(healthcheck, 기록의 디렉터리, 끝내는 시간, 명령), T-097(명령과 기록의 꼴), T-098(기록을 못 쓰게 하는 법, 도구 토큰과 거부의 사유), T-104(신원을 얻는 자리).
- `docs/backlog/inbox/T-086-pending-paths-in-design-docs.md`의 셋 가운데 `writer.openapi.yaml`의 것만 이 작업의 경로라 고쳤다. `docs/architecture/m3.md`와 ADR-T083-03의 것은 남아 있다.
