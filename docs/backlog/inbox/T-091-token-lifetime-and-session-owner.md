# 받는 쪽에서 도구 토큰의 수명을 볼지, 세션과 사용자의 묶음을 어디서 지키는지 적는다

- 제안한 작업: T-091 (`security-reviewer`의 제안, PR 103)
- 필요한 역할: architect(계약), security-reviewer
- 고칠 경로: contracts/tools/README.md, contracts/gateway/README.md, docs/decisions/ (정하면), services/mcp-servers/expense-ledger/

## 무엇이 왜 필요한가

둘 다 지금은 뚫리는 길이 아니다. 계약대로 구현됐고 서명 키는 진입 API만 갖는다. 가정이 글에 없어서 남긴다.

- 원장 MCP 서버는 토큰의 `exp`가 지나지 않았는지만 본다. `exp - iat`의 상한을 보지 않고 `iat`가 앞날인 토큰도 받는다. ADR-T083-02가 "받아들인 위험"의 크기를 "수명(300초) 안에"로 적었는데, 그 300초는 발급하는 쪽(진입 API)의 약속에만 기댄다. 토큰을 넘겨받는 대상을 늘리는 때에 받는 쪽에서도 상한을 볼지 함께 정한다.
- 상태 도구(`get_transfer_requests`)는 토큰의 `sid`만으로 읽는다. 같은 세션에 사용자만 다른 토큰도 그 세션의 신청을 본다. 세션과 사용자를 묶는 것은 진입 API의 일이다. "진입 API는 한 세션의 토큰을 그 세션의 사용자에게만 낸다"는 가정을 계약이나 M3의 한계(T-102)에 적거나 시험(T-099)으로 본다.

## 이것이 없으면

막히는 작업은 없다.
