---
id: T-071
title: 게이트웨이의 주소 결정을 설계와 실행 문서에 적기
role: architect
status: done
phase: 4
milestone: M2
depends_on: [T-069]
owns: [docs/architecture/m2.md, infra/README.md, docs/decisions/ADR-T069-01-gateway-resolves-names-every-time.md]
---

## 목표

T-069(PR 73)의 검토에서 나왔지만 다른 작업과 경로가 겹쳐 미룬 글을 정리한다. 게이트웨이가 이름을 요청마다 다시 푼다는 결정(ADR-T069-01)이 설계 문서와 실행 문서에 없었다. 게이트웨이가 부르는 상대를 확인하지 않는다는 것도 생략한 것으로 분명히 적혀 있지 않았다.

## 산출물

- `docs/architecture/m2.md`: 3절의 모듈 표와 4절에 결정 한 줄씩. 8절의 "생략한 것"에 게이트웨이가 원장 MCP 서버와 검사 서비스의 신원을 확인하지 않는다는 것.
- `infra/README.md`: 패키지를 고친 뒤 `gateway`를 다시 띄우지 않아도 되는 까닭.
- ADR-T069-01: 섞여 있던 "따를 것"을 규칙과 "받아들이는 것"으로 나눈다. 결정은 바꾸지 않는다.

## 완료 기준

- 동작, 설정, 계약을 바꾸지 않는다.
- `make check`가 통과한다. `code-reviewer`, `architect`(작성자와 다른 서브에이전트), `security-reviewer`(도구 경계의 글) 검토를 받았다.

## 결과

- 위 산출물을 모두 고쳤다. 글만 바꿨다.
- 8절에는 게이트웨이와 검사 서비스 사이만 적은 줄이 이미 있었다. 새 줄을 더하지 않고 그 줄을 원장 MCP 서버까지 넓혔다.
- ADR에 검사 서비스의 이름이 풀리지 않을 때 `failClosed`에 걸린다는 것이 설정값에서 미룬 것임을 적었다. DNS를 끊어 돌려 보지는 않았다.
- 검토(PR 75)에서 나온 것을 반영했다. 6절의 "검사 서비스가 게이트웨이에서 받는 것"에 빠져 있던 신원의 값을 더하고, 믿는 사람의 범위를 그 호스트의 Docker를 다룰 수 있는 사람까지 넓혀 적었다.
- 고치지 않은 것: `contracts/gateway/README.md`의 "허용" 절에서 `maxTtl` 항목에 같은 말이 두 번 나온다. 뜻은 맞다. 그 파일을 고칠 T-063의 산출물에 한 줄로 더했다(`owns` 밖).
- 번호는 조정자가 정해 주었다. 브랜치는 `claude/project-thread-9yh54y`다(프로젝트 스레드의 세션은 푸시할 브랜치가 정해져 온다).
- 검증: `make check` 통과. 글만 바꿔 통합 시험과 종단 시험은 로컬에서 돌리지 않았다.
