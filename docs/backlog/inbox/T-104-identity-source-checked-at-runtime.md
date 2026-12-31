# 신원의 방식의 짝을 실행 때도 닫히는 쪽으로 지킨다

- 제안한 작업: T-104 (`security-reviewer`의 재검토, PR 111)
- 필요한 역할: architect
- 고칠 경로: contracts/policy/, packages/policy/, services/approvals/, services/gateway/

## 무엇이 왜 필요한가

단계 2에서 `IDENTITY_MODE=oidc`인 구성에 `identity_source: policy_data`의 자료가 붙으면 역할을 뺀 사람과 운영자의 재개가 정책을 지난다(`contracts/identity/README.md`의 "방식"). 지금은 구성 시험(T-108)과 종단 시험(T-109)만 이 짝을 지킨다.

정책의 답에는 이미 `data_version`이 붙는다. `identity_source`도 함께 돌려주고, `oidc`인 승인 창구와 `roles`를 실어 묻는 검사 서비스가 답의 값이 `token`이 아니면 `policy_unavailable`, `policy_unchecked`로 닫으면 구성이 틀려도 권한이 넓어지지 않는다. 정책의 계약을 바꾸는 일이라 T-104에서 하지 않았다.

설계할 때 풀 것이 하나 있다(T-104의 `security-reviewer`와 `architect`의 3차 검토). 검사 서비스에는 방식의 설정이 없어 "`roles`가 실렸을 때"만 확인하면 운영자가 재개한 실행(역할 없이 나간다. ADR-0017)과 역할을 모두 뺀 사람의 호출이 확인을 건너뛴다. 닫아야 할 바로 그 경우다. `oidc`에서는 도구 토큰에 두 클레임을 빈 목록이라도 언제나 싣게 하는 길이 있다.

## 이것이 없으면

막히는 작업은 없다. 짝이 어긋난 구성이 시험 둘을 지나치면 실행 때 막는 것이 없다.
