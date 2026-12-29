---
id: T-065
title: make up이 게이트웨이와 검사 서비스를 늘 함께 다시 만들게 하기
role: platform-dev
status: done
phase: 4
milestone: M2
depends_on: [T-052, T-062]
owns: [infra/tools/up.sh, infra/tests/, infra/README.md, docs/decisions/ADR-T045-01-config-change-stops-tool-calls.md, docs/architecture/m2.md, contracts/gateway/README.md]
---

## 목표

`make up`은 이미지나 구성이 바뀐 컨테이너만 다시 만든다. 게이트웨이의 설정 파일과 파이썬 코드가 함께 바뀐 커밋을 받고 `make up`을 하면 `contract-check`만 새 파일을 보고 `gateway`는 옛 파일로 남아, 둘의 `allow` 규칙이 갈린다. 설정만 바뀐 커밋이면 둘 다 옛 규칙으로 남는다. 어느 쪽도 로그가 없다(ADR-T045-01). 표준 명령이 이 틈을 만들지 않게 한다.

## 산출물

- `infra/tools/up.sh`: 띄울 때 `contract-check`와 `gateway`를 언제나 함께 다시 만든다. 다른 서비스는 지금처럼 바뀐 것만 다시 만든다.
- `infra/README.md`, ADR-T045-01, `docs/architecture/m2.md` 6절, `contracts/gateway/README.md`의 "남는 틈"에서 `make up`이 틈을 만든다는 글을 새 동작에 맞춘다. 하나만 손으로 다시 띄우는 경우의 틈은 그대로 남는다.

## 완료 기준

- 띄워 둔 상태에서 설정 파일을 바꿔치기하고 `make up`을 하면 두 컨테이너가 같은 새 파일을 본다. 파이썬 이미지가 함께 바뀐 때와 바뀌지 않은 때를 모두 본다. 결과를 "결과"에 적는다.
- `make check`와 `make check-integration`이 통과한다. `code-reviewer`, `security-reviewer`(도구 경계), `architect`(`contracts/`) 검토를 받았다.

## 참고

- `depends_on`의 T-052는 `infra/tools/`와 `infra/README.md`를 `owns`로 가져 겹친다.
- PR 61의 재검토가 이 작업에서 하라고 남긴 제안 넷이 위 산출물에 없다(`up.sh`가 규칙이 갈리는 순간을 만들지 않는 순서, `contracts/gateway/README.md`의 문장 순서, `owns` 밖인 `infra/compose.yaml`의 주석, `docs/architecture/m2.md` 8절의 한정). 시작할 때 두 댓글을 읽는다: [architect 재검토](https://github.com/jaehoonlee00/AIAgentHub/pull/61#issuecomment-8197123278), [security-reviewer 재검토](https://github.com/jaehoonlee00/AIAgentHub/pull/61#issuecomment-8197123572).
- M2 검증(T-053)은 이 작업을 기다리지 않는다. 운영 설정에 계약이 걸린 도구가 없어 지금 새는 업무가 없다.

## 결과

- `infra/tools/up.sh`: 이미지를 만든 다음 `gateway`를 먼저 멈추고 `gateway`와 `contract-check`를 지운 뒤에 띄운다. 그래서 둘은 부를 때마다 함께 새로 만들어지고, 옛 규칙의 `gateway`가 새 규칙의 `contract-check`에 묻는 순간이 없다(PR 61 architect의 제안). 이미지를 만들다 실패하면 떠 있던 둘은 그대로다. 띄우기가 끝나면(실패한 때에도) 두 컨테이너가 보는 설정 파일의 해시를 견주고, 다르거나 읽지 못하면 `gateway`를 멈추고 실패한다. 둘을 만드는 사이에 파일이 또 바꿔치기된 때를 잡으려고 산출물에 더한 것이다. `make up`, `make up-langfuse`, `infra/tools/cloud.sh up`이 모두 이 스크립트를 부른다.
- 시험: `infra/tests/test_up.py`(Docker 없이, 가짜 `compose.sh`로 부르는 순서와 실패했을 때의 일을 본다), `infra/tests/test_compose.py`의 `test_up_shows_a_replaced_config_to_both_services`(진짜 구성에 설정의 사본을 붙여 바꿔치기한 뒤 두 컨테이너가 새 파일을 보는지 본다. 설정만 바뀐 때와 `contract-check`의 구성도 바뀐 때). 뒤의 시험은 고치기 전의 `up.sh`로 돌리면 둘 다 실패한다.
- 글: `infra/README.md`, ADR-T045-01, `docs/architecture/m2.md` 4절, 6절, 8절, `contracts/gateway/README.md`의 "남는 틈"을 새 동작에 맞췄다. PR 61의 제안 넷을 모두 반영했다(`up.sh`의 순서, `contracts/gateway/README.md`의 문장 순서, `infra/compose.yaml`의 주석, `m2.md` 8절의 "그 자리에서 고친").
- `owns` 밖: `infra/compose.yaml`의 주석 두 줄(PR 61 architect의 제안. 이 경로를 `doing` 중인 작업은 없다).

### 완료 기준의 확인 (실제 플랫폼 구성)

`infra/compose.yaml`을 다른 프로젝트 이름으로 띄우고(Docker 29.10.2, Compose 5.8.1, 클라우드 세션) `services/gateway/config.yaml`을 새 파일로 바꿔치기한 뒤 `up.sh`를 불러, 두 컨테이너 안에서 `sha256sum /etc/agentgateway/config.yaml`을 견줬다.

| `up.sh` | 바꾼 것 | `contract-check`가 본 파일 | `gateway`가 본 파일 |
|---|---|---|---|
| 고치기 전 | 설정만 | 새 것 | 옛 것 |
| 고치기 전 | 설정과 파이썬 코드 | 새 것 | 옛 것 |
| 고친 뒤 | 설정만 | 새 것 | 새 것 |
| 고친 뒤 | 설정과 파이썬 코드 | 새 것 | 새 것 |

- 작업 파일의 "설정만 바뀐 커밋이면 둘 다 옛 규칙으로 남는다"는 이 환경에서 맞지 않았다. 아무것도 바꾸지 않아도 `build`마다 `aiagenthub-python:local`의 이미지 ID가 달라져 파이썬 서비스가 매번 다시 만들어진다. 그래서 고치기 전에는 설정만 바꿔도 규칙이 갈렸다. 까닭은 보지 않았고 `docs/backlog/inbox/T-065-python-image-id-changes-every-build.md`로 남겼다.
- 고친 `up.sh`에서 `gateway`가 내려가 있는 시간은 7초쯤이었다(컨테이너 이벤트로 한 번 잰 것).
- `docker compose up --force-recreate contract-check gateway`는 Compose 5.8.1에서 옛 것 둘을 지운 뒤에 새 것을 띄웠다. `up.sh`는 이 순서에 기대지 않는다.

### 검토에서 나온 것 (PR 67)

- security-reviewer가 실제 구성으로 둘을 만드는 사이의 바꿔치기를 재현했다. 견줌이 잡아 `gateway`를 멈췄다. 같은 바꿔치기에 `runtime`이 뜨지 못하면 처음의 `up.sh`는 견주지 않고 끝나 갈린 둘이 남았다(막는 지적). 띄우다 실패한 때에도 견주게 고쳤다.
- 견주기 전, 다른 서비스가 준비되기를 기다리는 몇 초 동안은 `gateway`가 갈린 규칙으로 떠 있다. 견주는 것은 내용이라 같은 내용의 새 파일로 바꿔치기된 것은 지나간다. 둘 다 고치지 않고 ADR-T045-01과 `contracts/gateway/README.md`에 적었다.

### 확인하지 못한 것

- 실패한 길의 견줌은 가짜 `compose.sh`로만 보았다(고친 뒤의 재검토가 실제 구성으로 보았으면 PR 67의 댓글에 있다).
- `gateway`가 새로 만들어진 뒤, 다시 만들어지지 않은 `runtime`의 도구 호출이 그대로 되는지는 돌려 보지 않았다.
- 바꿔치기한 설정의 `allow` 규칙이 달라졌을 때 도구 호출의 결과가 달라지는지는 보지 않았다. 두 컨테이너가 같은 파일을 보는 것까지만 보았다.
