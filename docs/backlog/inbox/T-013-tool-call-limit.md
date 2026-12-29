# 한 번에 부르는 도구 호출 수의 상한

- 제안한 작업: T-013
- 필요한 역할: architect (계약), backend-dev (구현)
- 고칠 경로: contracts/common.md, contracts/harness/README.md, services/harness/

## 무엇이 왜 필요한가

`AGENT_MAX_MODEL_CALLS`는 모델 호출만 센다. 모델이 응답 하나에 도구 호출을 많이 넣으면 모두 동시에 나간다. 보안 검토에서 150개가 한꺼번에 나가는 것을 확인했다. 도구 결과에 섞인 지시문이 이를 유도하면 게이트웨이와 원장에 부하가 몰린다. 응답 하나의 호출 수나 동시 실행 수를 제한하고, 넘었을 때의 동작을 계약에 적는다.

## 이것이 없으면

막히는 작업은 없다. M1에 넣지 않는다면 `docs/architecture/m1.md` 7절에 생략한 것으로 적는다.
