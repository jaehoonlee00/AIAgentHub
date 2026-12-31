---
id: T-110
title: 금고의 종단 시험 (AC-M3-28~30)
role: qa-engineer
status: todo
phase: 5
milestone: M3
depends_on: [T-109]
owns: [evals/e2e/vault/]
---

## 목표

원장의 DB 비밀번호가 금고 밖에 없는데도 조회와 전용이 되고, 금고가 없으면 실행되지 않으며, 비밀번호를 바꿔도 이어지는 것을 종단에서 확인한다.

## 산출물

- `evals/e2e/vault/`에 AC-M3-28, 29, 30의 시험. AC-M3-28은 저장소, 띄우는 설정, 서비스의 환경 변수, 로컬의 비밀 파일에서 비밀번호를 찾고, 금고의 기록에서 서비스가 읽은 것을 본다.
- AC-M3-30: 서비스를 다시 띄워야 하는지는 T-104의 계약대로다. 다시 띄우지 않고 되는 것을 본다.

## 완료 기준

- 기준마다 PRD의 "이것이 관찰된다"가 모두 단언으로 있다. 금고가 없는 동안의 실패가 계약 위반, 권한 없음과 구별되어 남는다.
- 시험이 금고와 DB의 비밀번호를 바꾼 뒤 처음으로 되돌린다. 뒤의 시험이 영향을 받지 않는다.
- 구현의 틀린 곳을 찾았을 때는 T-098의 완료 기준과 같게 한다.
- `make check`, `make e2e`가 통과한다. `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- 기댈 답은 계약(`contracts/vault/README.md`)의 것이다. 금고가 내려가 있어도 서비스는 떠 있고, 승인이 503 `credentials_unavailable`로 끝나며 신청이 그대로다. `migrate`에 준 처음 비밀번호로는 접속이 거절된다(AC-M3-28). 한 서비스의 토큰으로 다른 서비스의 경로는 403이다. 읽은 서비스는 금고의 감사 기록에서 본다. 금고의 포트는 호스트에 열려 있지 않으므로 교체는 컨테이너 안에서 시킨다.
- 원장 MCP 서버의 컨테이너 확인은 포트만 보아 금고가 없어도 healthy다(`contracts/vault/README.md`의 "상태 확인"). `up --wait`는 이 서버가 금고에서 값을 받는 것을 보장하지 않는다. 도구 호출이 성공하는지로 기다리고, 금고 탓인지는 `tool.failed` 로그의 `reason`으로 본다. 도구의 답에는 그 사유가 없다.
- 금고를 내리는 것만으로는 503 `credentials_unavailable`이 나지 않는다. 서비스가 읽은 비밀번호를 쥐고 있어서다. `infra/tools/vault.sh cut <서비스>`가 토큰을 거두고 비밀번호를 바꿔 그 상태를 만들고, `up.sh --stage2`(개발용은 `make up-stage2`)가 되돌린다. 교체는 `vault.sh rotate <역할>`이다(T-108).
- 시험에 `pytestmark = pytest.mark.stage2_only`를 붙인다. 그러면 `make e2e`가 단계 2의 구성에서 돌린다(`evals/README.md`의 "두 구성에서 돌리기"). `infra/tools/`의 스크립트는 `stack._call("vault.sh", "cut", "expense-ledger-writer", *FILES)`처럼 종단 시험의 설정으로 부른다. 되돌리는 `up.sh`는 컨테이너를 새로 만들어 로그를 비우고 Keycloak의 키도 바꾼다. `tool_calls()`의 셈과 담아 둔 로그인 토큰이 어긋나므로, 시험의 끝에서만 부르거나 그 둘을 함께 다룬다.

## 결과

(끝낼 때 채운다)
