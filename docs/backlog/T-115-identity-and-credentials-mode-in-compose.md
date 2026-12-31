---
id: T-115
title: 신원과 자격증명의 방식을 고르는 두 변수를 지금의 구성에 먼저 넣기, 단계 2의 의존성 선언
role: platform-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-103, T-104]
owns: [infra/, .env.example, contracts/common.md, scripts/tests/test_env_example.py, services/approvals/pyproject.toml, services/mcp-servers/expense-ledger/pyproject.toml, uv.lock]
---

## 목표

단계 2의 구현 작업 셋(T-105, T-106, T-107)이 시작할 수 있게 길을 연다. 계약(`contracts/common.md`의 "단계 2에서 더하는 것")은 `IDENTITY_MODE`와 `LEDGER_CREDENTIALS_SOURCE`에 기본값을 두지 않았다. 없으면 서비스가 뜨지 않는다. 구현 작업은 `infra/`를 고치지 못하는데 `make e2e`를 통과해야 하므로, 변수가 구성에 먼저 들어가 있어야 한다. 서비스가 아직 읽지 않는 변수는 구성에 있어도 해가 없다.

## 산출물

- 지금의 모든 구성(`infra/compose.yaml`, 종단 시험의 구성, 구성 시험이 띄우는 것)에서 `runtime`과 `approvals`에 `IDENTITY_MODE=header`를, `expense-ledger`와 `expense-ledger-writer`에 `LEDGER_CREDENTIALS_SOURCE=env`를 준다. `.env.example`에도 넣는다.
- `contracts/common.md`: 두 변수를 "단계 2에서 더하는 것"의 표에서 "M3에서 더하는 것"의 표(머리가 `변수`, `쓰는 곳`인 표. 구성과 `.env.example`을 보는 시험이 읽는다)로 옮긴다. 뜻과 값은 바꾸지 않는다. "단계 2에서 더하는 것"에는 옮겼다는 한 줄을 남긴다.
- `contracts/common.md`의 오류 코드 표의 `ledger_unavailable` 줄에, 실행 서비스가 커밋의 성패를 모르는 것은 이 코드가 아니라 500 `internal_error`라는 것을 더한다(T-093의 설계 검토).
- 의존성 선언 둘. 둘 다 잠금 파일에 이미 있는 판이라 라이선스를 새로 볼 것이 없다.
  - `services/approvals/`에 `pyjwt[crypto]==2.15.1`(로그인 토큰의 검증. T-106이 쓴다).
  - `services/mcp-servers/expense-ledger/`에 `httpx2==2.18.4`(금고 읽기. T-107이 쓴다).
- 서비스를 구성 밖에서 직접 띄우는 자리가 `infra/`와 `evals/`에 있는지 센다. 있으면 `infra/`의 것은 여기서 넣고, `evals/`의 것은 결과에 적어 조정자에게 알린다(변수를 읽기 시작하는 작업이 깨진다).

## 완료 기준

- 구성 시험: 네 서비스에 두 변수가 위 값으로 들어 있다. 개발용 구성과 종단 시험의 구성 모두다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(`contracts/common.md`), `code-reviewer` 검토를 받았다. 비밀이나 권한에 닿는 변경은 없지만 신원의 방식을 정하는 변수이므로 `security-reviewer` 검토도 받는다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간. 정해진 값을 정해진 자리에 넣는 일이다.
- 단계 1의 판정(T-103) 뒤에 시작한다. 검증하는 동안 구성을 바꾸지 않으려는 것이다.
- 이 작업은 `oidc`나 `vault`를 넣지 않는다. 단계 2의 구성은 T-108이 만든다.
- 서비스의 통합 시험이 프로세스를 직접 띄우는 자리(`services/*/tests/`)는 변수를 읽기 시작하는 작업이 자기 경로에서 고친다.
- 진입 API(T-105)가 공개 키를 읽는 데 `httpx2`를 쓰겠다면 `services/api/pyproject.toml`에 선언이 필요하다. 표준 라이브러리로도 된다. T-105가 정하고 자기 경로에서 넣는다(잠금 파일이 바뀌면 이 작업과 차례를 맞춘다).

## 결과

(끝낼 때 채운다)
