---
id: T-073
title: 바뀐 것이 없으면 make up이 파이썬 서비스를 다시 만들지 않게 하기
role: platform-dev
status: done
phase: 4
milestone: M2
depends_on: [T-051, T-065]
owns: [infra/compose.yaml, infra/tools/compose.sh, infra/tools/up.sh, infra/tests/test_compose.py, infra/tests/test_up.py, infra/README.md, docs/decisions/ADR-T045-01-config-change-stops-tool-calls.md]
---

## 목표

아무것도 바꾸지 않아도 이미지를 만들 때마다 `aiagenthub-python:local`의 ID가 달라져, `make up`을 다시 부르면 `runtime`과 `expense-ledger`가 매번 다시 만들어진다. 원인을 찾아 고친다. 같은 경로의 작은 일 둘(T-051의 검토에서 나온 둘째와 셋째)을 함께 한다. 조정자가 제안함의 셋을 묶어 번호를 붙였다.

## 산출물

- `infra/compose.yaml`: 바뀐 것이 없으면 이미지 ID가 그대로이게 한다.
- `infra/tests/test_compose.py`: 위의 것과, `evals/real_model/compose.eval.yaml`이 `infra/compose.yaml`과 맞물리는지 보는 시험.
- `infra/README.md`: 바뀐 동작과 평가 구성 한 줄.

## 완료 기준

- 바꾼 것 없이 `make up`을 두 번 부르면 `runtime`과 `expense-ledger`의 컨테이너가 그대로다. 시험이 이것을 본다.
- 다른 Docker(옛 이미지 저장소)에서도 원인이 같은지 확인한다.
- 평가 구성의 서비스 이름이나 컨테이너 안의 경로가 어긋나면 시험이 실패한다.
- `make check`와 `make check-integration`이 통과한다. `code-reviewer`와 `security-reviewer` 검토를 받았다.

## 결과

### 원인 (재현해서 확인했다)

이미지의 내용은 같은데 ID만 달라졌다. 까닭은 둘이다. 첫째는 Compose의 버전과 상관없이 서비스를 다시 만들게 한다. 둘째는 Compose 5.1.3(GitHub CI)에서만 그렇고, 5.8.1에서는 ID가 달라져도 서비스는 그대로였다.

- **네 서비스가 같은 태그를 두고 겨뤘다.** Compose는 만든 이미지에 서비스의 이름을 라벨(`com.docker.compose.service`)로 넣는다. `runtime`, `expense-ledger`, `contract-check`, `migrate`가 저마다 `build`를 가져, 라벨만 다른 이미지 넷이 `aiagenthub-python:local`을 차례로 쥐었다. 마지막이 무엇인지는 부를 때마다 달랐다.
- **출처 증명에 만든 시각이 들어간다.** containerd 이미지 저장소에서는 이미지 ID가 증명까지 묶은 목록의 해시라, 서비스 하나만 만들어도 달라진다. 하나만 만들고 `BUILDX_NO_DEFAULT_ATTESTATIONS=1`을 주면 그대로였다. 제안 파일의 "이 값을 주어도 그랬다"는 첫째 원인이 남아서였을 것이다(추정).

옛 이미지 저장소(overlay2, `containerd-snapshotter=false`)를 쓰는 데몬을 따로 띄워, 네 서비스가 이미지를 함께 쓰는 작은 구성을 여섯 번씩 만들었다. 고치기 전의 모양은 ID가 넷(서비스마다 하나), 고친 모양은 하나였다. containerd 저장소에서는 여섯과 하나였다. 그래서 첫째 원인은 다른 Docker에서도 난다.

### 고친 것

- `infra/compose.yaml`: 파이썬 이미지는 `runtime`만 만들고 나머지 셋은 이름으로 쓴다. 이미지가 없을 때 바깥에서 찾지 않게 `pull_policy: never`를 준다.
- `infra/tools/compose.sh`: `BUILDX_NO_DEFAULT_ATTESTATIONS=1`로 출처 증명을 뺀다. 처음에는 `compose.yaml`에 `provenance: false`를 적었는데, CI의 Compose 5.1.3이 이것을 조용히 듣지 않아 시험이 CI에서만 실패했다. 같은 버전을 받아 재현했다.
- `infra/tests/test_compose.py`: 이미지를 만드는 서비스가 하나인지, 바꾼 것 없이 `up.sh`를 다시 불렀을 때 `runtime`, `expense-ledger`, `postgres`의 컨테이너와 이미지 ID가 그대로인지 본다. 평가 구성은 개발용 구성과 합쳐 붙이는 원본 여섯만 바뀌고 나머지가 같은지 본다.
- `infra/README.md`: 이미지 ID가 그대로인 까닭, 평가 구성이 끝나도 남는다는 말, 아래의 절차. ADR-T045-01의 "까닭은 보지 않았다"를 고쳤다.

### 컨텍스트 패키지가 바뀐 때

지금까지는 `make up`마다 파이썬 서비스가 모두 새로 떠서, 패키지를 고친 뒤 `make up`만 불러도 세 서비스가 새 판을 읽었다. 이미지 ID만 고치면 새로 만드는 `contract-check`만 새 판을 읽는다(사본의 "잔액"의 뜻을 바꿔 확인했다). `runtime`과 `expense-ledger`는 서로 같은 옛 판이라 어긋남을 알아채지 못하고 옛 정의로 답한다. 그래서 `infra/tools/up.sh`가 띄운 뒤 셋이 로그 `context.loaded`에 적은 판을 견줘, `contract-check`와 다른 서비스를 다시 시작한다(조정자의 요청). `test_compose.py`가 실제 구성으로, `test_up.py`가 가짜 명령으로 본다.

- 띄운 뒤 다시 시작하기까지의 몇 초 동안은 판이 섞여 있다.
- 도구 토큰의 키를 떠 있는 동안 다시 만든 때도 `runtime`이 모른다(PR 78의 `security-reviewer`). 로그에 남지 않아 같은 방법으로 알 수 없다. 다시 시작하는 절차를 `infra/README.md`에 적고 `docs/backlog/inbox/T-073-make-up-notices-remade-key.md`로 남겼다.

### 검증

- `infra/compose.yaml`로 이미지를 세 번 만들어 ID가 같았다. 다른 프로젝트 이름으로 만든 뒤 다시 만들어도 앞의 ID로 돌아왔다. `up.sh`를 두 번 불러 `runtime`과 `expense-ledger`의 컨테이너가 그대로였다.
- 새 시험은 고치기 전의 `infra/compose.yaml`에서 실패한다. 평가 구성의 시험은 서비스 이름, 컨테이너 안의 경로, 읽기 전용을 하나씩 어긋나게 한 사본에서 모두 실패했다.
- `make check`, `make check-integration`의 결과는 PR에 있다. `make e2e`는 병합 직전의 CI가 돌린다.

### 확인하지 못한 것

- 실제 모델로 평가 구성을 띄우는 것은 돌리지 않았다(이 작업에 필요 없다).
- 보통의 개발 컴퓨터(Docker Desktop)와 Compose 5.1.3, 5.8.1이 아닌 버전에서는 돌려 보지 않았다.
