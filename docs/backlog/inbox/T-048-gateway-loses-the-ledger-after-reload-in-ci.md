# CI에서 패키지를 읽는 서비스를 다시 띄운 뒤 게이트웨이가 원장에 닿지 못한 적이 있다

- 제안한 작업: T-048
- 필요한 역할: qa-engineer (원인이 게이트웨이의 설정이면 platform-dev)
- 고칠 경로: evals/e2e/conftest.py (`reload_context`, `restore`), 원인에 따라 services/gateway/, infra/compose.e2e.yaml

## 무엇이 왜 필요한가

PR 70의 커밋 3cfaa44에서 GitHub CI의 `e2e` 작업이 한 번 실패했다(실행 52626625943, `17 failed, 56 passed, 1 error`). `evals/`가 똑같은 바로 앞 커밋 bb203cb는 CI에서 통과했다. 시험 코드가 조금 다른 그 앞의 두 커밋(4163dbd, 035a5af)도 통과했다. 클라우드 세션에서는 이 실패를 본 적이 없다.

**본 것** (그 실행의 서비스 로그. 시각은 UTC)

- 22:30:01에 `test_ac_m2_12_each_trace_points_at_its_own_version`의 `edit_package`가 `expense-ledger`, `contract-check`, `runtime`을 함께 다시 띄웠고, 셋은 22:30:07~09에 떴다. 22:30:00까지 되던 게이트웨이의 원장 연결이 22:30:11부터 실패했다. `server/discover`와 `initialize`가 모두 HTTP 500이고 오류는 `upstream call failed: Connect: Connection refused (os error 111)`이다. 하네스에는 `call_failed`, 직접 보낸 호출에는 `MCPError: failed to send message`로 보였다.
- 그동안 원장은 떠 있었다. `service.started`(0.0.0.0:9101)를 남겼고, 22:30:00부터 22:36:00까지 `tool.received`는 한 줄도 없다.
- 처음 다시 성공한 것은 22:35:39의 `initialize`다. 끊긴 시간은 약 5분 30초다.
- 그 사이 원장은 여섯 번 더 다시 떴다. 22:30:21에는 세 서비스가 함께, 22:30:28~49의 네 번은 원장만, 22:34:15에는 원장과 `runtime`이 떴다(DB를 멈추는 시험). 어느 것 뒤에도 바로 돌아오지 않았다.
- 오류의 글은 `contract-check`의 상태를 따라 바뀌었다. 떠 있을 때는 `Connection refused`였다. 멈춰 있던 두 구간(22:34:21~22:34:42, 22:35:07~22:35:56)에는 `Host is unreachable (os error 113)`이나 `deadline has elapsed`였다. 다시 성공한 22:35:39도 `contract-check`가 멈춰 있던 때다.
- 실패한 시험은 17개다(`evals/e2e/context/` 3개, `evals/e2e/contract/` 14개). 오류 1건은 그 14개 가운데 하나(`test_ac_m2_10_stopped_database_is_unchecked_not_a_violation`)의 뒷정리에서 났다. 처음 실패한 시험 뒤로 16개가 번졌다. 시험마다 되돌리는 `restore`는 서비스가 떠 있고 읽은 판이 맞는지만 보아 이것을 알아채지 못했다.

**추정** (확인하지 못했다)

- 여러 컨테이너를 함께 다시 띄울 때 `expense-ledger`와 `contract-check`의 주소가 서로 바뀌었고, 게이트웨이가 원장의 옛 주소를 계속 썼다. 그러면 연결은 9101을 듣지 않는 `contract-check`로 가서, 떠 있으면 거절되고 멈춰 있으면 닿지 않는다. 위의 오류의 글과 들어맞지만 원장과 `contract-check`의 주소가 로그에 없어 확인하지 못했다. 게이트웨이의 로그에는 부르는 쪽의 주소(`src.addr`)만 있다.
- 클라우드 세션(Docker 29.10.2)에서 `reload_context`를 열두 번 불러 컨테이너의 주소를 견줬는데 한 번도 바뀌지 않았다. 재현하지 못했다.

**할 일**

- 원인을 확인한다. CI에서 실패할 때 컨테이너의 주소(`docker inspect`)와 게이트웨이가 연결한 주소를 남기면 가려진다. 지금 CI는 서비스마다 로그의 끝 500줄만 남긴다(`.github/workflows/e2e.yml`).
- 주소가 바뀌는 것이 맞으면 `reload_context`가 서비스를 하나씩 다시 띄우거나 주소를 고정하고, 게이트웨이(agentgateway 1.8.1)가 이름을 언제 다시 푸는지 본다. 운영 구성에서도 같은 일이 날 수 있는지가 함께 갈린다.
- `restore`가 되돌린 뒤 게이트웨이를 거친 호출 하나가 원장에 닿는지 보면, 한 시험의 고장이 뒤의 시험으로 번지지 않는다.

## 이것이 없으면

`edit_package`를 쓰는 종단 시험이 CI에서 가끔 엉뚱한 이유로 실패한다. 실패하면 구현의 결함처럼 읽히고, 병합 조건의 "CI가 초록"을 채우려고 다시 돌려야 한다.
