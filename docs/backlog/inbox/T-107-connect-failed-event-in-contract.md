# 로그 사건 `credentials.connect_failed`를 계약에 적기

- 제안한 작업: T-107
- 필요한 역할: architect(계약의 글)
- 고칠 경로: contracts/vault/README.md, contracts/common.md

## 무엇이 왜 필요한가

원장의 두 서비스는 `vault`에서 새 접속을 맺지 못할 때마다 `credentials.connect_failed`(`warning`)에 `role`과 `error_type`을 남긴다. 비밀번호를 교체한 뒤의 다시 읽기와 DB의 장애를 로그에서 가르는 데 쓴다. 계약의 사건 목록에는 `credentials.read`와 `credentials.unavailable`만 있다. PR 127의 `architect`가 받아들이면서 계약에 더하자고 했다. 같은 파일을 고치는 T-116의 제안(`T-116-vault-must-hash-passwords.md`)과 묶으면 좋다.

`LEDGER_DATABASE_TARGET`의 `sslpassword`, `passfile`, `service` 인자도 함께 정하면 좋다. 계약이 막는 것은 `user`와 `password`뿐이라 서비스는 이 셋을 받는다(PR 127의 `security-reviewer`와 `code-reviewer`).

## 이것이 없으면

막히는 작업은 없다. 로그를 계약만 보고 읽는 쪽이 이 사건을 모른다.
