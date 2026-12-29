---
id: T-052
title: 클라우드 실행 도구의 검토 제안 반영
role: platform-dev
status: done
phase: 4
milestone: M2
depends_on: [T-045]
owns: [infra/tools/, infra/tests/test_cloud.py, infra/tests/test_model_relay.py, infra/README.md]
---

## 목표

T-030의 재검토(PR 43의 `code-reviewer`, `security-reviewer` 재검토 댓글)가 남긴 막지 않는 제안 여덟을 반영한다. M2의 실모델 평가(T-054)가 이 도구로 돈다. 급하지 않아서 `infra/`를 쥔 T-045 뒤에 둔다.

## 산출물

- `cloud.sh`의 준비 확인을 `relay.log`의 "듣는 중" 줄을 기다리는 것으로 바꾼다.
- 허용 목적지를 통제 대상인 `runtime` 안에서 읽지 않게 한다. 호스트에서 `.Config.Env`로 읽거나 `--allow`를 `호스트:포트` 글자만 받게 한다.
- 게이트웨이 주소 대조가 `IPAM.Config`의 첫 항목만 보는 것(IPv6가 먼저 오는 환경).
- `docker inspect` 시간 초과 분기의 시험.
- `model_relay.py`가 요구하는 파이썬의 최소 버전을 적는다(f-string 식 안의 `\r\n`).
- README의 두 문장: "1초 안"(Docker가 느리면 최대 5초), "터널 안은 TLS라서"("보지 않는다"가 정확하다).
- `up`과 `down` 사이에 `CLOUD_RELAY_PORT`가 바뀌고 pid 파일을 잃은 경우는 고칠지 정하고 이유를 적는다.

## 완료 기준

- 제안 여덟마다 반영했는지, 하지 않았으면 왜인지 "결과"에 있다.
- `infra/tests/`의 시험과 `make check`가 통과한다. `infra/tools/cloud.sh up`으로 띄워 실제 모델에 질문 하나가 닿는다. T-030의 보안 검토가 돌려 본 표(다른 호스트, 다른 출발지는 거부)를 다시 돌려 같은 결과다.
- `security-reviewer`와 `code-reviewer` 검토를 받았다.

## 참고

- 막히는 작업은 없다. T-054는 이 작업을 기다리지 않는다. 둘이 같은 때 돌면 T-054는 병합된 `main`의 도구를 쓴다.
- T-045가 클라우드 구성에 `contract-check`를 넣은 뒤다. 그 구성과 맞는지 함께 본다.

## 결과

PR 43의 재검토 댓글 둘이 남긴 제안 여덟을 모두 반영했다. 하지 않은 것은 없다.

| 제안 | 낸 역할 | 한 일 |
|---|---|---|
| 준비 확인이 틀릴 수 있다 | code-reviewer | `cloud.sh`가 포트가 열렸는지 대신, 띄우기 전 `relay.log`의 끝에서부터 `듣는 중: 주소:포트 (pid 번호)` 줄을 기다린다. 프로그램은 포트를 잡은 뒤에 자기 번호를 넣어 이 줄을 적는다. 다른 것이 포트를 쥐고 있으면 줄이 나오지 않아 실패한다 |
| f-string 식 안의 `\r\n` | code-reviewer | `model_relay.py`의 docstring과 `infra/README.md`에 파이썬 3.12 이상이라고 적었다. `cloud.sh`가 띄우기 전에 이 컴퓨터의 `python3` 버전을 보고 낮으면 이유를 알린다 |
| `docker inspect` 시간 초과 분기의 시험 | code-reviewer | 답하지 않는 가짜 `docker`로 시간 초과를 실제로 내는 시험과, 받던 주소도 그동안은 거절하는 시험을 더했다. 없어진 컨테이너, 멈춘 컨테이너, 네트워크에 없는 경우도 함께 본다 |
| 게이트웨이 대조가 `IPAM.Config`의 첫 항목만 본다 | code-reviewer | 기본 브리지의 모든 범위의 게이트웨이를 읽어 그 가운데 하나와 같은지 본다. IPv6 범위가 먼저 오는 경우의 시험이 있다 |
| 허용 목적지를 `runtime` 안에서 읽는다 | security-reviewer | 둘 다 했다. `cloud.sh`는 `docker inspect`의 `.Config.Env`에서 이 컴퓨터가 읽고(값이 하나가 아니면 거절), `model_relay.py`의 `--allow`는 `호스트:포트` 글자(영문 소문자, 숫자, `.`, `-`)만 받는다. 대문자와 IPv6 주소 꼴(`[::1]:443`)은 받지 않는다 |
| README의 "1초 안" | security-reviewer | 출발지 행과 "막지 못하는 것"에 Docker의 답을 기다리는 최대 5초가 더해진다고 적었다 |
| README의 "터널 안은 TLS라서" | security-reviewer | "보지 않는다. TLS인지도 확인하지 않는다"로 고쳤다 |
| `up`과 `down` 사이에 `CLOUD_RELAY_PORT`가 바뀌고 pid 파일을 잃은 경우 | security-reviewer | 고쳤다. 포트가 아니라 `runtime` 컨테이너의 ID로 띄운 것을 찾아 끝내고, `make down` 뒤에 남았는지도 그렇게 본다. 그대로 두어도 1~2초 안에 스스로 끝나지만, 남은 것을 보지 못한 채 "남아 있지 않다"고 알리는 것이 틀린 말이라서 고쳤다. `runtime` 컨테이너가 이미 없으면 찾지 않고(그때는 프로그램이 스스로 끝난다) 확인하지 않았다고 알린다 |

- 묶을 주소(`model-relay.host`)는 여전히 `runtime` 안에서 읽는다. 그 값은 기본 브리지의 게이트웨이와 같을 때만 쓰므로 PR 43에서 받아들인 그대로다.
- 시험이 `cloud.sh`를 부를 수 있게 기록을 둘 곳을 `CLOUD_STATE_DIR`로 바꿀 수 있게 했다. `infra/tests/test_model_relay.py`가 가짜 `docker`로 `sync`와 `down`을 부른다(Docker 없이 `make check`에서 돈다).

확인한 것 (클라우드 세션, `contract-check`가 든 T-045 뒤의 구성)

- `infra/tools/cloud.sh up`으로 여섯 컨테이너가 모두 떴고, 진입 API에 보낸 질문 하나가 실제 모델(`gpt-5.4-mini`)에 닿아 도구를 부르고 `completed`로 끝났다.
- PR 43의 보안 검토가 돌린 표를 다시 돌려 같은 결과다.

| 출발지 | 보낸 것 | 결과 |
|---|---|---|
| runtime | 모델 호스트로 `CONNECT` (1.1, 1.0, 대문자 섞인 호스트와 다른 헤더) | `200` |
| runtime | 다른 호스트, 포트 80, `HTTP/1.9`, `HTTP/1.1junk`, 끝에 점, `GET http://`, 소문자 `connect` | 모두 `403` |
| `edge`의 다른 컨테이너, 기본 브리지 컨테이너, postgres | `CONNECT` | 한 바이트도 받지 못하고 닫힘 |
| 호스트 | 루프백 / 게이트웨이 주소 | 연결 거절 / reset |
| gateway, expense-ledger, contract-check | 연결 | `Network is unreachable` |

- `sync` 뒤에도 `200`이었다. `relay.pid`를 지우고 `CLOUD_RELAY_PORT`를 바꿔 `down`을 불렀을 때 프로그램과 컨테이너가 남지 않았다.
- 확인하지 못한 것: 파이썬 3.12보다 낮은 `python3`에서의 알림(이 세션은 3.13뿐이다), 기본 브리지에 IPv6 범위가 실제로 있는 Docker(가짜 `docker`로만 봤다).

PR 63의 첫 검토가 낸 제안 가운데 셋을 반영했다: 컨테이너 안에서 받은 주소가 IPv4 주소 한 줄인지 대조 앞에서 본다(security-reviewer), `down`이 컨테이너가 없어 찾지 못한 때는 "확인하지 않았다"고 알린다(둘 다), 호스트가 없는 주소와 포트 0을 뜻대로 가린다(둘 다). 남긴 것은 PR 63의 댓글에 있다: `.Config.Env`를 JSON으로 읽기, pid 파일을 잃은 채 부른 `sync`, 파이썬 버전 알림과 "남아 있다" 갈래의 시험, `pipefail`과 `grep -q`.

이 PR은 `owns` 밖인 `docs/backlog/T-065-make-up-recreates-gateway-pair.md`의 "참고"에 한 줄을 더했다. PR 61의 재검토 댓글 둘을 가리킨다.
