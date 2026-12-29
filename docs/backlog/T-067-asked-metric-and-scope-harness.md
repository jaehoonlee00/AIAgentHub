---
id: T-067
title: 하네스가 묻지 않은 지표의 조회를 막고 대화의 조회 조건을 붙이기
role: backend-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-048, T-050, T-066]
owns: [libs/context/, services/harness/, contracts/context/, evals/e2e/, evals/src/, evals/tests/]
---

## 목표

ADR-T066-01의 셋을 구현한다. 정의에 없는 말을 모델이 다른 지표로 바꿔 조회해도 값이 나가지 않고, 이어 묻는 질문의 조건을 코드가 모아 준다.

## 산출물

- `libs/context/`: "이름의 자리"(긴 이름이 짧은 이름을 덮는다)로 고르기를 고치고, "물은 지표"와 "대화의 조회 조건"을 만드는 함수를 더한다. 약속은 `contracts/context/README.md`에 있다.
- `contracts/context/bindings.json`과 `bindings.schema.json`에 `metric_arguments`를 더한다. 라이브러리의 사본도 같은 PR에서 고친다. 계약의 글에서 "T-067이 … 넣는다"는 문장을 지운다.
- `services/harness/`: `contracts/harness/README.md`의 "컨텍스트 패키지" 6번(`not_asked`)과 7번.
- 바뀐 동작에 맞춘 시험. `libs/context/tests/test_select.py`의 M1 첫 질문은 `group.travel`을 더는 고르지 않는다. 종단 시험의 기대값이나 가짜 모델의 대본이 묻지 않은 지표를 조회하면 대본을 고친다. 수용 기준의 기대값은 고치지 않는다.

## 완료 기준

- 단위 시험: "국내출장비"만 있는 질문이 `group.travel`을 고르지 않고, "국내출장비와 출장비"는 고른다. "가용 잔액"이 `term.balance`를, "집행률"이 `집행`을 말로 고르지 않는다.
- 단위 시험: 낱말을 코드에 적지 않고 막는다. 시험은 정의에 없는 말 여럿과, 이름을 바꾼 다른 패키지로도 본다.
- 하네스 시험(가짜 모델): Q7에 모델이 "잔액", "가용 잔액", "집행률"을 넘기면 가짜 게이트웨이에 닿는 호출이 0이고 `error_kind`가 `not_asked`다. "불용액"을 넘기면 닿는다. "얼마나 남았어"에 "잔액"과 "가용 잔액"은 닿는다. "잔액"이 집행 잔액을 가리키는 판에서는 "가용 잔액"이 막힌다. 앞 질문의 지표를 잇는 질문("팀별로는?")의 조회는 닿는다. `context`가 없는 에이전트는 달라지지 않는다.
- 조회 조건의 글이 계약의 꼴이고, 체크포인트에 남지 않고, 모델 호출 스팬의 입력에는 있다. 조건이 모두 이번 질문에 있으면 붙지 않는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `code-reviewer`, `architect`(`contracts/`), `security-reviewer`(도구 호출의 길) 검토를 받았다.

## 참고

- 임시 코드가 프로젝트 파일의 `t-066/prototype.patch`에 있다. 그대로 옮기지 않는다. 견주는 것이 설계와 다르고(말이 아니라 풀린 지표를 견준다) 시험이 없고 도구의 이름이 코드에 박혀 있다. 파일이 없어도 계약의 글로 만들 수 있다.
- 실제 모델은 부르지 않는다. 재는 것은 T-068이다. `packages/agent-defs/`의 지침도 고치지 않는다.
- `make e2e` 전체는 클라우드 세션에서 11분쯤 걸린다. 디렉터리를 골라 돌리거나 백그라운드로 돌린다.

## 결과

(끝낼 때 채운다)
