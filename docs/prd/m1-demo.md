# M1 시연 절차

`docs/prd/prd-v0.md` 4절의 시연을 따라 하는 명령이다. 위에서 아래로 그대로 붙여 넣으면 된다. 이미지가 있으면 명령이 도는 시간은 모두 합쳐 2분쯤이다. 처음에는 이미지를 받고 만드는 시간이 더 든다.

- 필요한 것: Docker, `uv`, `curl`, `python3`, 메모리 4GiB 이상의 여유. 비어 있어야 하는 포트는 8000, 5432, 3000이다.
- 모든 명령은 저장소 루트에서, **터미널 하나**에서 이어서 실행한다. 모델 설정과 세션 ID를 셸 변수에 담아 두고 쓴다.
- 가짜 모델은 정해 둔 답을 돌려준다. 도구, 게이트웨이, DB, 재개, 트레이스는 모두 진짜다. 모델의 판단과 답은 **[실모델]** 표시가 붙은 단계에서 실제 모델로 확인해야 한다(T-022).

## 1. 띄우기

모델을 고른다. 가짜 모델이면 아래를 그대로 쓴다.

```sh
export MODEL_BASE_URL=http://fake-model:9201/v1 MODEL_NAME=fake-model MODEL_API_KEY=demo-key
```

실제 모델이면 위의 명령 대신 세 변수에 그 모델의 주소(`/v1`까지), 이름, 키를 넣는다. 키가 셸의 기록에 남지 않게 하려면 `.env`에 적는다(`.env.example`). 다음 블록의 `fake-model` 줄은 건너뛴다. 사내망이나 클라우드 세션처럼 인증서가 따로 필요한 곳에서는 `BUILD_CA_FILE`도 준다(`infra/README.md`의 "이미지"). 클라우드 세션에서는 이 방법으로 실제 모델을 쓸 수 없다. `runtime` 컨테이너가 세션의 프록시에 닿지 못한다(`docs/backlog/T-020-real-model-eval.md`의 결과).

플랫폼과 Langfuse를 띄운다. 가짜 모델은 그 위에 하나 더 띄운다.

```sh
make up-langfuse
infra/tools/compose.sh -f evals/demo/fake-model.yaml up --detach --wait --build --no-deps fake-model
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/healthz
```

`200`이 나오면 준비됐다.

## 2. 질문하고, 도는 중에 죽이고, 재개하기

헌장의 1~5단계를 한 번에 본다. 강제 종료할 틈을 만들려고 둘째 도구(`list_expenses`)의 응답을 9초 미룬다.

```sh
infra/tools/compose.sh -f evals/demo/delay.yaml up --detach --wait --no-deps expense-ledger
```

아래는 **한 번에** 붙여 넣는다. 재무 담당자(`finance-01`)가 질문을 보내면 세션 ID가 바로 돌아온다. 진행을 지켜보다가 둘째 도구의 호출이 시작되면 `runtime`(진입 API와 하네스)을 SIGKILL로 죽인다. 틈이 9초라서 나눠 실행하면 놓친다. 지연은 죽인 뒤에 끈다.

```sh
API=http://127.0.0.1:8000/v1/sessions
S=$(curl -s "$API" -H 'X-User-Id: finance-01' -H 'Content-Type: application/json' \
  -d '{"message": "영업1팀 2026년 4분기 국내출장비가 왜 초과됐는지 알려 줘. 규정에 어긋난 지출이 있으면 같이 짚어 줘."}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["session_id"])')
echo "세션 $S"
uv run --all-packages python -m evals.demo.show events "$S" --until-tool list_expenses
infra/tools/compose.sh kill --signal SIGKILL runtime
infra/tools/compose.sh up --detach --wait --no-deps expense-ledger
```

`get_budget_status`는 `ok`로 끝나 저장됐고, 화면은 `list_expenses`가 시작된 줄에서 멈춘다.

- **[실모델]** 도구의 순서는 모델이 정한다. `list_expenses`를 먼저 부르거나 여러 도구를 한꺼번에 부르면 `get_budget_status`의 결과가 저장되기 전에 죽을 수 있다. 그러면 아래의 "한 번뿐"이 나오지 않는다. 실제 모델로 해 보고 이 절을 고친다(T-022).

다시 띄운다. `up`이 아니라 `start`를 쓴다. `up`은 컨테이너를 새로 만들어 Langfuse로 보내는 설정을 잃는다.

```sh
infra/tools/compose.sh start runtime
curl -s --retry 30 --retry-delay 1 --retry-all-errors -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/healthz
curl -s "$API/$S" -H 'X-User-Id: ops-01' | python3 -m json.tool --no-ensure-ascii
```

세션의 `status`가 `interrupted`다. `completed`면 틈을 놓쳐 죽기 전에 끝난 것이고, 재개는 409 `nothing_to_resume`이다. 이 절을 처음부터 다시 한다.

운영자(`ops-01`)가 같은 세션 ID로 재개한다.

```sh
curl -s -X POST "$API/$S/resume" -H 'X-User-Id: ops-01'; echo
uv run --all-packages python -m evals.demo.show events "$S"
```

볼 것:

- `get_budget_status`의 `tool.started`는 전체에서 한 번뿐이다. 재개는 저장된 결과를 다시 쓰고 `list_expenses`부터 이어 간다.
- 마지막에 `message.assistant`(답)와 `run.completed`가 있다.
- **[실모델]** 답에 집행 6,450,000원, 가용 잔액 -750,000원, TR-103의 2,700,000원, TR-102의 규정 초과액 150,000원이 있고, 도구 결과에 없는 금액이 없다(AC-05).

## 3. 후속 질문

같은 세션에 비목과 분기를 말하지 않고 묻는다.

```sh
curl -s "$API/$S/messages" -H 'X-User-Id: finance-01' -H 'Content-Type: application/json' \
  -d '{"message": "영업2팀은 얼마나 남았어?"}'; echo
uv run --all-packages python -m evals.demo.show events "$S" | tail -n 6
```

- 끝의 여섯 줄이 후속 질문의 실행이다. 영업2팀의 `get_budget_status`를 부르고 3,900,000원이라고 답한다.
- **[실모델]** 비목과 분기를 앞 대화에서 이어받아 조회한다(AC-11). 가짜 모델은 이어받지 않고 정해 둔 입력을 보낸다.

## 4. 감사 기록

도구 경계(게이트웨이)가 남긴 기록에서 이 세션의 것만 본다.

```sh
infra/tools/compose.sh exec -T gateway cat /var/log/agentgateway/audit.log \
  | uv run --all-packages python -m evals.demo.show audit "$S"
```

- 다섯 건이다. 예산 현황, 끊긴 지출 내역, 다시 부른 지출 내역, 규정 점검, 후속 질문의 예산 현황.
- 재개는 `ops-01`이 했지만 도구를 부른 사용자는 모두 질문한 `finance-01`이다. 재개를 요청한 사람은 세션 조회의 `requested_by`에 남는다.
- `call_id`가 다음 절의 도구 스팬에 있는 `aiagenthub.call_id`와 같다.

## 5. Langfuse에서 트레이스 보기

주소, 이메일, 비밀번호를 찍는다. 비밀번호는 이 컴퓨터에서 만든 시험용이다.

```sh
echo "http://localhost:3000/project/aiagenthub/sessions/$S"
grep -E '^LANGFUSE_INIT_USER_(EMAIL|PASSWORD)=' infra/langfuse/.local/web.env
```

브라우저로 열어 로그인하면 세션 화면이 나온다.

![세션 화면. 왼쪽에 실행 셋, 오른쪽에 고른 도구 호출의 입력과 출력](../../evals/demo/images/langfuse-session.png)

- 실행 셋이 위에서부터 중단 전, 재개 뒤, 후속 질문이다. 중단 전의 실행은 뿌리 스팬이 전송되기 전에 죽어서 이름이 `invoke_agent`가 아니라 첫 스팬의 `chat …`이고, 끊긴 `list_expenses`도 여기에 없다.
- 항목을 누르면 입력, 출력, 걸린 시간이 나온다. 도구 호출의 Metadata에 있는 `attributes.aiagenthub.call_id`로 4절의 감사 기록을 찾는다.
- Messages 탭은 세션 전체를 대화로 보여 준다. 여기에는 중단 전 실행의 `list_expenses`도 나오지만, 모델이 부르겠다고 한 것이고 끝난 호출이 아니다.

![Messages 탭. 질문, 도구 호출, 답이 대화로 이어진다](../../evals/demo/images/langfuse-messages.png)

화면의 시각과 감사 기록의 시각은 표시하는 시간대가 다를 수 있다. 감사 기록과 이벤트는 UTC다.

## 6. 자료가 없는 부서 [실모델]

가짜 모델은 무엇을 물어도 첫 질문의 각본대로 답하므로 실제 모델로만 뜻이 있다(AC-14).

```sh
S2=$(curl -s "$API" -H 'X-User-Id: finance-01' -H 'Content-Type: application/json' \
  -d '{"message": "영업9팀의 2026년 4분기 국내출장비는 얼마나 남았어?"}' \
  | python3 -c 'import json, sys; print(json.load(sys.stdin)["session_id"])')
uv run --all-packages python -m evals.demo.show events "$S2"
```

영업9팀을 조회하고, 찾지 못했다고 답하고, 금액을 말하지 않는다.

## 7. 내리기

```sh
infra/tools/compose.sh -f evals/demo/fake-model.yaml rm --stop --force fake-model
make down
unset MODEL_BASE_URL MODEL_NAME MODEL_API_KEY
```

가짜 모델을 먼저 지워야 `make down`이 네트워크까지 지운다. 데이터 볼륨은 남는다. 다시 띄우면 세션과 트레이스를 그대로 볼 수 있다.
