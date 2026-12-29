# CI에서 패키지를 읽는 서비스를 다시 띄운 뒤 게이트웨이가 원장에 닿지 못한 적이 있다

- 제안한 작업: T-048
- 필요한 역할: qa-engineer (원인이 게이트웨이의 설정이면 platform-dev)
- 고칠 경로: evals/e2e/conftest.py (`reload_context`, `restore`), 원인에 따라 services/gateway/, infra/compose.e2e.yaml

## 무엇이 왜 필요한가

PR 70의 커밋 3cfaa44에서 GitHub CI의 `e2e` 작업이 한 번 실패했다(실행 52626625943). 같은 시험 코드의 앞 커밋 셋(4163dbd, 035a5af, bb203cb)은 CI에서 통과했고, 3cfaa44는 문서 한 줄만 다르다. 클라우드 세션에서는 `make e2e`가 거듭 통과했다.

**본 것** (그 실행의 서비스 로그)

- `test_ac_m2_12_each_trace_points_at_its_own_version`이 `edit_package`로 세 서비스(`expense-ledger`, `contract-check`, `runtime`)를 다시 띄운 직후(22:30:07)부터, 게이트웨이를 거친 모든 호출이 `server/discover`에서 `upstream call failed: Connect: Connection refused`로 끝났다. 하네스에는 `call_failed`, 직접 보낸 호출에는 `MCPError: failed to send message`로 보였다.
- 그동안 원장은 떠 있었다. `service.started`(0.0.0.0:9101)를 남겼고 `tool.received`는 한 줄도 없었다. 곧 게이트웨이의 연결이 원장이 아닌 곳으로 갔다.
- 뒤의 시험들이 세 서비스를 다섯 번 더 다시 띄웠는데도 그대로였다. 3분 40초 뒤 DB를 멈추는 시험이 `expense-ledger`와 `runtime` 둘만 다시 띄우자(22:34:15) 돌아왔다.
- 그 사이의 시험 18개가 실패했다(`evals/e2e/context/`의 3개, `evals/e2e/contract/`의 15개). 시험마다 되돌리는 `restore`는 서비스가 떠 있고 판이 맞는 것만 보아 이것을 알아채지 못했다.

**추정** (확인하지 못했다)

- `docker compose restart`로 여러 컨테이너를 함께 다시 띄울 때 컨테이너의 주소가 서로 바뀌었고, 게이트웨이가 `expense-ledger`의 옛 주소를 계속 썼다. 로그에는 컨테이너의 주소가 없어 확인하지 못했다.
- 클라우드 세션(Docker 29.10.2)에서 `reload_context`를 열두 번 불러 컨테이너의 주소를 견줬는데 한 번도 바뀌지 않았다. 재현하지 못했다.

**할 일**

- 원인을 확인한다. CI에서 실패할 때 컨테이너의 주소(`docker inspect`)와 게이트웨이가 연결한 주소를 로그에 남기면 가려진다.
- 주소가 바뀌는 것이 맞으면 `reload_context`가 서비스를 하나씩 다시 띄우거나 주소를 고정하고, 게이트웨이가 이름을 다시 푸는지(agentgateway 1.8.1) 본다. 운영 구성에서도 원장만 다시 띄우면 같은 일이 날 수 있는지가 함께 갈린다.
- `restore`가 되돌린 뒤 게이트웨이를 거친 호출 하나가 원장에 닿는지 보면, 한 시험의 고장이 뒤의 시험 열일곱 개로 번지지 않는다.

## 이것이 없으면

`edit_package`를 쓰는 종단 시험(`evals/e2e/context/`, `evals/e2e/contract/`, `evals/e2e/base/`)이 CI에서 가끔 엉뚱한 이유로 실패한다. 본 것은 네 번 가운데 한 번이다. 실패하면 구현의 결함처럼 읽히고, 병합 조건의 "CI가 초록"이 다시 돌려야 채워진다.
