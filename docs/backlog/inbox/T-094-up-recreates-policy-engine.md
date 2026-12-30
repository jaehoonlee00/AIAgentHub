# 정책이나 자료를 고친 뒤 `make up`이 정책 엔진을 다시 만들게 하기

- 제안한 작업: T-094
- 필요한 역할: platform-dev
- 고칠 경로: infra/tools/up.sh, infra/tests/test_up.py, infra/README.md

## 무엇이 왜 필요한가

`opa`는 정책(`transfer.rego`, `authz.rego`)과 자료(`data/`)를 시작할 때 한 번 읽는다. `docker compose up`은 붙인 파일의 내용이 바뀐 것을 변경으로 보지 않아, 정책이나 자료를 고친 뒤 `make up`을 다시 불러도 `opa`는 옛 것으로 계속 판정한다. 한도를 낮추거나 신청할 수 있는 사람을 뺀 변경이 반영되지 않은 채 남는다. 지금은 손으로 `--force-recreate opa`를 부르라고 `infra/README.md`에 적어 두었다.

`infra/tools/up.sh`가 `gateway`와 `contract-check`를 부를 때마다 새로 만드는 것처럼 `opa`도 함께 새로 만들거나, 떠 있는 `opa`가 답하는 `data_version`과 저장소의 자료에서 계산한 값을 견줘 다르면 다시 만든다. `infra/tools/up.sh`는 T-094의 `owns` 밖이라 고치지 않았다.

## 지금 드러나는 곳

판정 기록의 `policy.data_version`이 자료의 판이다. 자료를 고쳤는데 이 값이 그대로면 옛 자료로 판정한 것이다. 정책 파일만 고친 것은 이 값으로 드러나지 않는다.
