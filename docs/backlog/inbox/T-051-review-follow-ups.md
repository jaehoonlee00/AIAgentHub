# T-051의 검토에서 나온, T-051의 경로 밖의 일 둘

- 제안한 작업: T-051 (PR 69의 `code-reviewer`, `security-reviewer` 검토)
- 필요한 역할: platform-dev
- 고칠 경로: `infra/tests/` (1), `infra/README.md` (2)

## 무엇이 왜 필요한가

1. **`evals/real_model/compose.eval.yaml`이 `infra/compose.yaml`과 맞물리는지 보는 시험이 없다.** 덧붙이는 파일은 서비스 이름(`gateway`, `contract-check`, `runtime`)과 컨테이너 안의 경로에 기댄다. `infra/compose.yaml`에서 이름이나 경로가 바뀌면 실제 모델로 돌릴 때에야 드러난다. `infra/tests/`의 다른 덧붙이는 파일처럼 `docker compose config`로 합쳐 보고 세 서비스가 시험 설정과 사본을 읽기 전용으로 붙이는지 보면 `make check-integration`에서 잡힌다.
2. **`infra/README.md`에 평가 구성이 나오지 않는다.** `evals.real_model.run`은 띄워 둔 개발용 구성을 바꾸고(게이트웨이의 시험 설정, 시험용 에이전트의 정의) 끝나도 그대로 둔다. 띄울 때 쓴 명령을 다시 부르면 돌아온다. 이 말이 `evals/real_model/README.md`에만 있어서, 구성을 띄우는 문서만 읽은 사람은 왜 `expense-tester`의 호출이 통하는지 알 수 없다. 한 줄과 가리키는 링크면 된다.

## 급한 정도

둘 다 급하지 않다. 함께 있던 PRD의 실모델 기준 글 두 곳은 T-072가 정했다.
