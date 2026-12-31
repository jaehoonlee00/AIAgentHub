---
id: T-106
title: 승인 창구의 토큰 검증, 정책이 역할과 부서를 토큰에서 읽기
role: backend-dev
status: todo
phase: 4
milestone: M3
depends_on: [T-103, T-104]
owns: [services/approvals/, packages/policy/, services/gateway/, contracts/gateway/reference-config.yaml, contracts/pending/gateway/]
---

## 목표

승인 창구가 Keycloak의 토큰만 받고, 정책이 역할과 책임지는 부서를 자료가 아니라 토큰에서 온 값으로 읽는다(`identity_source: token`). 규칙은 그대로이고 읽는 곳만 바뀐다. 계약은 T-104가 굳힌 것이다.

## 산출물

- 승인 창구: 로그인 토큰의 검증, `oidc`에서는 `X-User-Id`를 읽지 않는다. 정책의 물음에 토큰의 역할과 부서를 넣는다. 도구 토큰은 여전히 받지 않는다.
- 검사 서비스와 게이트웨이: 도구 토큰의 선택 클레임을 검사 서비스가 받아 정책의 물음(`subject.roles`, `subject.owns`)에 넣는다. 기준 설정을 바꿔야 하면 두 설정과 한 PR에서 바꾼다(`docs/03-workflow.md`의 "계약 먼저"). 지금 `contracts/pending/`은 없다(T-094가 지웠다). T-104가 바뀔 판을 `contracts/pending/gateway/reference-config.yaml`에 두었으면 그것을 `contracts/gateway/reference-config.yaml`로 옮기고 `pending/`을 지운다. 두지 않았으면 `owns`의 `contracts/pending/gateway/`는 쓰이지 않는다.
- 정책의 자료: 단계 2의 구성이 쓰는 자료(`identity_source: token`, `users`는 비어 있다)를 단계 1의 자료와 따로 둔다. 단계 1의 시험은 그대로 돈다.

## 완료 기준

- `opa test`: `token`에서 물음에 실린 역할과 부서로 판정하고 자료의 사용자를 읽지 않는다. 역할이 실리지 않은 물음(운영자의 재개)의 신청은 `not_requester`다.
- 승인 창구의 시험: AC-M3-23의 거부 넷. 토큰의 부서가 바뀌면 코드와 정책의 파일을 고치지 않고 판정이 바뀐다(AC-M3-26).
- 검사 서비스의 시험: 클레임이 없는 도구 토큰의 전용 신청은 거부다. 도구의 입력에 역할을 끼워도 읽지 않는다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `architect`(기준 설정을 바꿨으면), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Fable.
- 채우는 수용 기준: AC-M3-23(승인 창구), 25, 26.
- T-105, T-107과 함께 돈다. 진입 API가 클레임을 싣는 것(T-105)을 기다리지 않고, 시험이 만든 토큰으로 시험한다.
- T-087이 알린 것: `identity_source: token`의 규칙과 Rego 시험은 이미 있다(`packages/policy/`, ADR-T087-01). 물음에 실리지 않은 `roles`와 `owns`는 빈 목록으로 읽어 `not_requester`, `not_budget_owner`가 되고, 목록이 아닌 값과 빈 이름은 `not_permitted`다. 자기 승인은 `subject.id`와 `requested_by`를 글자 그대로 견준다. 토큰의 어느 클레임을 `subject.id`로 쓰는지, 신청할 때와 승인할 때 같은 글자(대소문자까지)로 오는지를 확인한다. 다르면 자기 승인이 허용된다.
- `identity_source`가 `token`일 때 정책은 빈 글만 이름이 아니라고 본다. 공백 한 칸인 이름이나 빈 부서 이름은 걸러 내지 않는다. 승인 창구와 검사 서비스가 `subject.id`의 형식을 본 뒤에 정책에 묻게 한다(조정자가 전한 것).

## 결과

(끝낼 때 채운다)
