---
id: T-069
title: 주소가 바뀐 원장과 검사 서비스를 게이트웨이가 바로 따라가게 하기
role: backend-dev
status: done
phase: 5
milestone: M2
depends_on: [T-045, T-047]
owns: [services/gateway/config.yaml, services/gateway/config.test.yaml, services/gateway/check_config.py, services/gateway/tests/test_check_config.py, contracts/gateway/reference-config.yaml, contracts/gateway/README.md, evals/e2e/conftest.py, evals/e2e/failure_boundary/test_gateway_follows_addresses.py, evals/README.md, docs/decisions/ADR-T069-01-gateway-resolves-names-every-time.md]
---

## 목표

PR 70의 CI에서 종단 시험이 패키지를 읽는 세 서비스를 다시 띄운 뒤 게이트웨이가 5분 30초 동안 원장에 연결하지 못했고(`Connect: Connection refused`) 시험 열일곱 개가 함께 실패했다. 원인을 재현하거나 기록으로 확인하고, 기다리거나 다시 시도하는 것으로 덮지 않고 원인이 있는 곳을 고친다. 조정자가 시작한 작업이고 번호도 이 작업이 붙였다(작업 파일이 없던 일).

## 산출물

- 원인의 확인과 그 기록
- 원인이 있는 곳의 수정, 그리고 다시 생기면 잡는 시험

## 완료 기준

- 같은 고장을 일부러 만들 수 있고, 고치기 전에는 실패하고 고친 뒤에는 통과하는 시험이 있다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `code-reviewer`, `security-reviewer`(도구 경계), `architect`(`contracts/`) 검토를 받았다.

## 결과

### 원인 (재현해서 확인했다)

시험 도구가 아니라 게이트웨이의 설정에 있었다. 개발용 구성과 운영 구성에서도 같은 일이 난다.

- agentgateway 1.8.1은 이름을 한 번 풀면 그 주소를 DNS가 준 시간 동안 담아 두고, 그 시간이 지나야 다시 푼다(`crates/agentgateway/src/client/dns.rs`). Docker 내장 DNS는 컨테이너 이름에 600초를 준다(`tools` 네트워크의 컨테이너에서 물어 보았다).
- Docker는 멈춘 컨테이너의 주소를 내놓고, 뜨는 컨테이너에 비어 있는 가장 낮은 주소를 준다. `expense-ledger`만 세 번 다시 띄우면 주소가 그대로였다. `expense-ledger`와 `contract-check`를 멈추고 반대 순서로 띄우면 주소가 맞바뀌었다. 여러 서비스를 한꺼번에 다시 띄우는 `docker compose restart a b c`(`reload_context`)에서는 뜨는 순서에 따라 이 일이 난다.
- 주소를 맞바꾼 뒤 게이트웨이를 거친 호출은 모두 CI와 같은 글(`upstream call failed: Connect: Connection refused (os error 111)`)로 끝났다. 30초마다 불러 565초째에 저절로 돌아왔다. 게이트웨이가 이름을 처음 푼 때부터 600초 뒤다.
- CI의 기록(PR 70, 커밋 3cfaa44, 작업 162854261984)과 맞는다. 실패는 세 서비스를 다시 띄운 22:30:07에 시작했고 22:35:39에 돌아왔다. 그 사이 원장만 다시 띄운 것은 소용이 없었고(하나만 다시 뜨면 주소가 그대로다), 옛 주소를 쥔 `contract-check`가 내려가 있던 22:34:37~39에만 오류가 `deadline has elapsed`와 `Host is unreachable`로 바뀌었다. 제안 파일의 "DB를 멈추는 시험이 둘만 다시 띄우자 돌아왔다"는 맞지 않는다. 그 뒤로도 1분 넘게 실패했다.

### 고친 것

- `contracts/gateway/reference-config.yaml`, `services/gateway/config.yaml`, `config.test.yaml`에 `config.dns.maxTtl: 0s`. 게이트웨이가 주소를 담아 두지 않고 요청마다 이름을 푼다(ADR-T069-01). 기다리거나 다시 시도하는 코드는 넣지 않았다. `reload_context`와 `restore`는 고치지 않았다.
- `services/gateway/check_config.py`: 이 값이 `0s`가 아니면 실패한다. 기준 설정까지 함께 바꾸거나 지워도 잡는다. 시험 다섯 경우를 더했다.
- `evals/e2e/conftest.py`: `address()`, `swap_addresses()`. `evals/e2e/failure_boundary/test_gateway_follows_addresses.py`가 두 주소를 맞바꾼 뒤 계약이 걸린 전용 신청(검사 서비스와 원장을 모두 거친다)과 하네스를 거친 실행이 통과하는지 본다.
- `contracts/gateway/README.md`("허용"의 검사 항목, "게이트웨이를 붙여 확인한 것"), `evals/README.md`(도구 표).
- `owns` 밖: `docs/backlog/T-053-m2-verification.md`의 `depends_on`에 T-069를 더했다(한 줄). T-053이 `evals/`를 가져 순서가 필요하고, M2 검증은 이 수정이 든 종단 시험으로 해야 한다.

### 검증

- 새 종단 시험: 수정이 있으면 통과, 시험 설정에서 `dns`를 빼면 `MCPError: failed to send message`로 실패(각 한 번).
- 손으로: 수정한 구성에서 두 주소를 두 방향으로 한 번씩 맞바꾸고 바로 불러 통과. 게이트웨이의 오류 로그 0줄.
- `make check`: 통과. `make check-integration`: 233 passed. `make e2e`: 56 passed, 9분 3초(클라우드 세션, Docker 29.10.2).

### 가정한 것, 확인하지 못한 것

- GitHub CI의 Docker에서도 주소를 주는 방식이 같다고 보았다(CI의 실패가 같은 모양이다). `swap_addresses()`는 주소가 맞바뀌지 않으면 그 사실을 말하며 실패한다.
- `maxTtl: 0s`에서 이름 풀이는 MCP 서버나 검사 서비스로 보내는 요청마다 일어난다. 소스(`crates/agentgateway/src/client/mod.rs`)에서 읽은 것이고 재지는 않았다. 종단 시험의 판정 시간(원장에 묻는 판정 중앙값 28ms)은 기준 안이다.
- 이 작업을 하는 동안 GitHub Actions가 계정 결제 문제로 시작되지 않았다. CI의 결과는 병합 전에 따로 확인한다.

### 검토에서 나온 것 (PR 73)

- 세 리뷰어의 처음 판정은 모두 병합 가능이었다. 제안 가운데 글에 관한 것을 반영했다. ADR의 결정자를 `architect`로, 절 이름을 `따를 것`으로, "연결할 때마다"를 소스에 맞춰 "요청마다"로, 뜨는 순서에 관한 글을 추정으로 고치고, DNS가 답하지 못하면 도구 호출이 멈춘다는 것을 적었다.
- 반영하지 않은 것: `docs/architecture/m2.md`(4절, 모듈 표)와 `infra/README.md`에 이 결정을 한 줄씩 적는 것. 두 경로를 다른 작업이 고치고 있어 건드리지 않았다. 게이트웨이가 원장과 검사 서비스를 이름 풀이만으로 믿는다(상대 인증 없음, 평문 HTTP)는 것이 생략한 것으로 적혀 있는지의 확인도 하지 않았다.

### 새로 생긴 일

- PR 70의 `docs/backlog/inbox/T-048-gateway-loses-the-ledger-after-reload-in-ci.md`는 이 작업으로 끝났다. 그 PR이 병합되면 기획자가 지운다. 제안의 셋째 항목(`restore`가 되돌린 뒤 호출 하나가 원장에 닿는지 보기)은 하지 않았다. 원인이 없어졌고, 시험마다 1초쯤 더 든다.
