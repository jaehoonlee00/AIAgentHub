# infra/README.md의 종단 시험 몫이 옛 수다

- 제안한 작업: T-142
- 필요한 역할: platform-dev
- 고칠 경로: infra/README.md

## 무엇이 왜 필요한가

T-142가 CI의 종단 시험을 넷에서 다섯 몫으로 늘렸다(`.github/workflows/check.yml`, `scripts/ci.py`의 `HEAVY`). `infra/README.md`의 "종단 시험" 절에 "넷으로 나눈 것 가운데 둘째 몫"(`E2E_PART=2/4`)과 "CI는 넷으로 나눠"가 남아 있다. `E2E_PART=2/5`와 "다섯으로"로 고친다. 실패하면 화면의 그림도 `infra/.local/e2e-logs/`에 남고 CI의 아티팩트 `e2e-screens-<몫>`으로 올라간다는 것을 함께 적는다.

## 이것이 없으면

막히는 작업은 없다. CI에서 실패한 몫을 `E2E_PART=2/4`로 다시 돌리면 다른 시험이 돈다.
