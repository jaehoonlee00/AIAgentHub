# 하네스가 정한 세부를 계약에 적기

- 제안한 작업: T-013
- 필요한 역할: architect
- 고칠 경로: contracts/common.md, contracts/harness/README.md

## 무엇이 왜 필요한가

T-013이 계약에 없던 것을 정했다. `OTEL_SDK_DISABLED=true`면 시작하지 않는다(설정 표). 모델의 408은 `model_unavailable`, 길이 제한에 잘린 답과 빈 답은 `model_error`다(오류 코드 표).

## 이것이 없으면

막히는 작업은 없다. `infra/`나 `evals/`를 만드는 쪽이 하네스 코드를 읽어야 안다.
