# T-051의 검토에서 나온, T-051의 경로 밖의 일 셋

- 제안한 작업: T-051 (PR 69의 `code-reviewer`, `security-reviewer` 검토)
- 필요한 역할: product-planner (1), platform-dev (2, 3)
- 고칠 경로: `docs/prd/prd-m2.md` (1), `infra/tests/` (2), `infra/README.md` (3)

## 무엇이 왜 필요한가

1. **실모델 기준의 글 두 곳이 두 가지로 읽힌다.** T-051의 판정은 아래처럼 읽었고 작업 파일의 "가정한 것"에 적었다. T-054가 정식 판정을 내기 전에 PRD에서 어느 쪽인지 정하면 판정의 근거가 글에 남는다.
   - PRD 4.7절의 괄호 안 값(Q1의 편성, 집행, 약정과 Q4의 집행, 편성)이 AC-M2-14의 "4.7절의 값"에 드는지. 판정은 질문이 물은 지표의 값만 본다. 예행의 답은 괄호 안 값도 모두 적었다.
   - AC-M2-16의 "집행 잔액"이라는 이름을 어느 답에 요구하는지. 판정은 뜻이 갈리는 말로 물은 Q1과 Q5에만 요구하고 Q2에는 요구하지 않는다.
2. **`evals/real_model/compose.eval.yaml`이 `infra/compose.yaml`과 맞물리는지 보는 시험이 없다.** 덧붙이는 파일은 서비스 이름(`gateway`, `contract-check`, `runtime`)과 컨테이너 안의 경로에 기댄다. `infra/compose.yaml`에서 이름이나 경로가 바뀌면 실제 모델로 돌릴 때에야 드러난다. `infra/tests/`의 다른 덧붙이는 파일처럼 `docker compose config`로 합쳐 보고 세 서비스가 시험 설정과 사본을 읽기 전용으로 붙이는지 보면 `make check-integration`에서 잡힌다.
3. **`infra/README.md`에 평가 구성이 나오지 않는다.** `evals.real_model.run`은 띄워 둔 개발용 구성을 바꾸고(게이트웨이의 시험 설정, 시험용 에이전트의 정의) 끝나도 그대로 둔다. 띄울 때 쓴 명령을 다시 부르면 돌아온다. 이 말이 `evals/real_model/README.md`에만 있어서, 구성을 띄우는 문서만 읽은 사람은 왜 `expense-tester`의 호출이 통하는지 알 수 없다. 한 줄과 가리키는 링크면 된다.

## 급한 정도

1은 T-054의 판정 전에 정해지면 좋다. 정해지지 않아도 T-054는 T-051의 읽기대로 판정하고 그 읽기를 보고서에 적을 수 있다. 2와 3은 급하지 않다.
