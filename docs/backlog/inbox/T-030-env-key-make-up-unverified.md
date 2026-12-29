# 키를 `.env`에 넣고 `make up`만으로 실제 모델에 닿는지 확인하기

- 제안한 작업: T-030
- 필요한 역할: qa-engineer (실행은 키를 가진 사람의 컴퓨터가 필요하다)
- 고칠 경로: docs/prd/m1-verification.md, evals/real_model/README.md

## 무엇이 왜 필요한가

실제 모델의 확인(T-022, T-030)은 모두 클라우드 세션에서, 세션의 프록시가 키를 붙이는 길로 했다. 클라우드 세션 밖의 보통 컴퓨터에서 `.env`에 `MODEL_BASE_URL`, `MODEL_NAME`, `MODEL_API_KEY`를 넣고 `make up`만으로 `evals/real_model/run.py`가 답을 받는지는 아무도 확인하지 않았다. 클라우드 세션에는 키의 값이 없고(프록시가 바깥에서 붙인다) 프록시를 거치지 않는 길도 없어서, 에이전트는 이 길을 돌려 볼 수 없다.

키를 가진 사람이 자기 컴퓨터에서 아래를 돌리고 끝난 상태(0이면 통과)와 결과 파일의 이름을 알려 주면 된다.

```
cp .env.example .env    # MODEL_* 셋을 채운다
make up
uv run --all-packages python -m evals.real_model.run
make down
```

## 이것이 없으면

막히는 작업은 없다. 폐쇄망 운영에서 쓰게 될 길(프록시 없이 `runtime`이 엔드포인트를 직접 부르는 길)이 실제 모델로는 확인되지 않은 채 남는다. 가짜 모델로는 같은 길을 `make e2e`가 확인하고 있다.
