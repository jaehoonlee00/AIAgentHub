---
id: T-065
title: make up이 게이트웨이와 검사 서비스를 늘 함께 다시 만들게 하기
role: platform-dev
status: todo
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

(끝낼 때 채운다)
