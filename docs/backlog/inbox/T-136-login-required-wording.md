# `login_required`의 설명이 콘솔의 계약과 어긋난다

- 제안한 작업: T-136
- 필요한 역할: platform-dev(T-141이 `contracts/common.md`를 고칠 때 함께)
- 고칠 경로: contracts/common.md

## 무엇이 왜 필요한가

`contracts/common.md`의 오류 표는 `login_required`를 "아무것도 넘기지 않았다"고 설명한다. 콘솔의 계약은 이미 넘긴 조회가 로그아웃으로 끊긴 때에도 401 `login_required`를 준다(`contracts/console/README.md`의 "로그아웃"). "바뀐 것이 없다"가 맞다.

## 이것이 없으면

막히는 작업은 없다. 조회라 화면의 동작도 달라지지 않는다.
