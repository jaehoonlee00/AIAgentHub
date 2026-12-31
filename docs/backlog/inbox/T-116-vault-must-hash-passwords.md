# 금고의 연결 설정에 `password_authentication: scram-sha-256`을 계약으로 적기

- 제안한 작업: T-116
- 필요한 역할: architect(계약의 한 줄), T-108을 맡은 platform-dev
- 고칠 경로: contracts/vault/README.md, T-108의 구성

## 무엇이 왜 필요한가

T-104는 금고의 연결 설정에 `password_authentication: scram-sha-256`을 넣고 확인했다(`docs/spikes/stage-two-check.md`의 표). `contracts/vault/README.md`의 "금고를 준비하는 쪽이 지킬 것"에는 이 값이 없다. 빠지면 금고가 바꾼 비밀번호가 평문으로 SQL 문장에 실려 DB의 로그에 남을 수 있다. PR 123의 `security-reviewer`가 짚었고, 빠졌을 때를 돌려 보지는 않았다.

## 이것이 없으면

막히는 작업은 없다. T-108이 이 값을 빠뜨려도 시험이 알려 주지 않는다. T-108의 구성 시험이 연결 설정의 이 값을 보거나, 문장 기록을 켠 DB의 로그에 교체한 비밀번호가 없는지를 보면 된다.
