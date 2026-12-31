# `LEDGER_DATABASE_TARGET`에 둘 수 없는 인자를 마저 정하기

- 제안한 작업: T-107 (PR 127의 `security-reviewer`와 `code-reviewer`)
- 필요한 역할: architect(계약의 글), backend-dev(원장의 두 서비스)
- 고칠 경로: contracts/vault/README.md, services/mcp-servers/expense-ledger/

## 무엇이 왜 필요한가

`contracts/vault/README.md`가 접속 주소에서 막는 것은 `user`와 `password`뿐이다. 서비스는 `sslpassword`, `passfile`, `service` 인자를 받는다. 셋 다 비밀이나 다른 접속 설정을 금고 밖에서 들여올 수 있다. 막을지, 둔다면 왜 두는지를 계약에 적고 서비스가 따르게 한다.

`T-107-connect-failed-event-in-contract.md`의 나머지 절반이다. 사건의 이름은 T-108이 계약에 적었다.

## 이것이 없으면

막히는 작업은 없다. 저장소의 구성은 셋을 쓰지 않는다.
