# 컨텍스트 패키지가 바뀌면 make up이 읽는 서비스를 모두 다시 띄우게 하기

- 제안한 작업: T-073
- 필요한 역할: platform-dev
- 고칠 경로: infra/tools/up.sh, infra/tests/, infra/README.md

## 무엇이 왜 필요한가

`packages/context`를 고치거나 `git pull`로 받은 뒤 `make up`만 부르면 `contract-check`만 새 판을 읽고 `runtime`과 `expense-ledger`는 옛 판으로 남는다. Compose는 붙인 파일의 내용이 바뀐 것을 변경으로 보지 않는다. T-073 전에는 이미지 ID가 매번 달라져 우연히 셋 다 새로 떴다. 지금은 `infra/README.md`의 절차(둘을 먼저 다시 시작한다)로만 막는다. 세 서비스는 시작할 때 읽은 판을 로그 `context.loaded`에 적으므로, `up.sh`가 띄운 뒤 셋의 판을 견줘 다르면 알리거나 옛 판의 것을 다시 시작하면 된다. 도구 토큰의 개인 키(`infra/.local/keys`)를 다시 만든 때도 `runtime`이 모르는 같은 종류의 일이라 함께 다룬다.

## 이것이 없으면

막히는 작업은 없다. 절차를 잊으면 `runtime`과 `expense-ledger`가 서로 같은 옛 판이라 하네스가 어긋남을 알아채지 못하고 옛 정의로 답한다. 계약이 걸린 도구의 호출은 `contract-check`가 조회 결과의 판을 견줘 `version_mismatch`로 막는다(설계의 글로 본 것이고 돌려 보지 않았다).
