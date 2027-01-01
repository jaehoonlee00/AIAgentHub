# M2 시연 절차

`docs/prd/prd-m2.md` 4절의 시연을 따라 하는 명령이다. 조직의 말로 묻고, 정의 한 줄을 바꿔 답이 따라 바뀌는 것을 보고, 답이 어떤 정의에 근거했는지 트레이스에서 찾고, 같은 정의가 도구 경계에서 신청을 막는 것을 본다.

- 필요한 것: Docker, `uv`, 메모리 4GiB 이상의 여유. 비어 있어야 하는 포트는 8000, 5432, 3000이고, 7절은 종단 시험의 포트도 쓴다.
- 모든 명령은 저장소 루트에서, **터미널 하나**에서 이어서 실행한다. 설정을 셸 변수에 담아 두고 쓴다.
- 질문은 PRD 4.7절의 번호로 보낸다(`evals/demo/ask.py`). 글은 화면의 `message.user` 줄에 나온다.
- 가짜 모델은 도구 입력과 답이 정해져 있다. 정의를 고르는 일, 시맨틱 조회, 원장, 게이트웨이, 검사 서비스, 트레이스는 모두 진짜다. **[실모델]** 표시는 실제 모델로만 볼 수 있는 것이다. T-054가 `gpt-5.4-mini`로 한 번 따라 해 적힌 값과 같은 것을 보았다. 실제 모델의 답은 매번 조금씩 다르고 드물게 틀린다(`docs/prd/m2-verification.md`의 "남은 약한 곳").
- M1의 시연(강제 종료와 재개)은 `docs/prd/m1-demo.md`에 있다.

## 1. 띄우기

모델을 고른다. 가짜 모델이면 아래를 그대로 쓴다.

```sh
export MODEL_BASE_URL=http://fake-model:9201/v1 MODEL_NAME=fake-model MODEL_API_KEY=demo-key
```

실제 모델이면 `docs/prd/m1-demo.md` 1절의 방법대로 세 변수를 준다. 다음 블록의 `fake-model` 줄은 건너뛴다. 클라우드 세션에서 실제 모델로 할 때는 이 문서의 `make up-langfuse` 자리에 `infra/tools/cloud.sh up --langfuse`를, `make down` 자리에 `infra/tools/cloud.sh down`을 쓴다. 사설 인증서가 필요한 곳에서는 `BUILD_CA_FILE`도 준다(`infra/README.md`의 "이미지").

정의 관리자가 컨텍스트 패키지를 검사한 뒤 띄운다.

```sh
uv run --all-packages python -m aiagenthub_context check
make up-langfuse
infra/tools/compose.sh -f evals/demo/fake-model.yaml up --detach --wait --build --no-deps fake-model
```

첫 명령이 찍는 `finance-budget@<64자>`의 뒷부분이 패키지의 **판**이다. 뒤에서 쓰므로 담아 둔다.

```sh
V1=$(uv run --all-packages python -m aiagenthub_context check | sed 's/.*@//'); echo "$V1"
```

## 2. 조직의 말로 묻기

한 세션에서 세 질문을 잇는다.

M3부터는 앞서 승인한 전용이 원장에 남아 있으면 값이 달라진다. 그때는 먼저 `make reset-ledger`로 처음의 원장으로 되돌린다(신청과 전용이 모두 지워진다).

```sh
uv run --all-packages python -m evals.demo.ask Q1 Q2 Q3
```

볼 것:

- `query_budget_metric`이 질문마다 **한 번**이다. 입력은 "영업본부", "출장비", "하반기"처럼 조직의 말 그대로이고, 본부를 부서로, 비목군을 비목으로, 반기를 분기로 푸는 일은 도구가 한다.
- `tool.completed` 줄에 풀린 지표, 값, 판이 나온다. Q1은 가용 잔액 19,150,000, Q2는 영업1팀 11,700,000, 영업2팀 7,950,000, 영업3팀 -500,000, Q3은 집행률 63.0이다.
- **[실모델]** Q1의 답에 "가용 잔액"이라는 이름과 편성, 집행, 약정이 있다. Q2는 부족한 팀으로 영업3팀만 든다. Q3은 본부, 비목군, 기간을 앞 대화에서 이어받는다.

나머지 질문은 저마다 새 세션에서 묻는다.

```sh
for q in Q4 Q5 Q6 Q7; do uv run --all-packages python -m evals.demo.ask $q; done
uv run --all-packages python -m evals.demo.ask Q8 Q8-2
```

| 질문 | 조회 값 | 볼 것 |
|---|---|---|
| Q4 | 집행률 82.7 | 부서 둘의 집행의 합을 편성의 합으로 나눈 값이다 |
| Q5 | 가용 잔액 -100,000 | |
| Q6 | 가용 잔액 5,950,000 | 개발2팀 해외출장비는 예산이 없어 빠졌다. **[실모델]** 답이 그것을 밝힌다 |
| Q7 | 정의되지 않음: 불용액 | 값이 없다. **[실모델]** 답이 정의에 없는 말이라고 하고 금액을 말하지 않는다 |
| Q8, Q8-2 | M1의 도구 셋을 쓴다 | M1의 첫 질문과 후속 질문이다. 답은 M1과 같다 |

## 3. 답의 근거를 트레이스에서 찾기

Q1 하나만 새 세션에서 묻고 세션 ID를 담아 둔다. 정의를 바꾼 뒤와 견줄 세션이다.

```sh
S1=$(uv run --all-packages python -m evals.demo.ask Q1 | sed -n 's/^세션 //p'); echo "$S1"
sleep 10    # Langfuse가 받은 스팬을 저장하는 시간
uv run --all-packages python -m evals.demo.trace session "$S1"
```

실행, 모델 호출, 도구 호출의 스팬마다 판이 나오고, 모델 호출에는 붙여 준 정의가, 도구 호출에는 계산에 쓴 정의가 `id@해시`로 나온다. 이 값은 하네스와 도구가 적은 것이고 모델의 글에서 뽑은 것이 아니다.

거꾸로, 판이나 정의로 그것을 쓴 세션을 찾는다. 둘째 줄은 "잔액"의 정의다.

```sh
uv run --all-packages python -m evals.demo.trace find "finance-budget@$V1"
B1=$(uv run --all-packages python -m evals.demo.trace session "$S1" | grep -o 'term\.balance@[0-9a-f]*' | head -n 1)
uv run --all-packages python -m evals.demo.trace find "$B1"
```

화면으로도 본다. 주소와 로그인 정보를 찍는다. 비밀번호는 이 컴퓨터에서 만든 시험용이다. 화면을 함께 보거나 녹화할 때는 미리 로그인해 두고 이 줄을 건너뛴다.

```sh
echo "http://localhost:3000/project/aiagenthub/sessions/$S1"
grep -E '^LANGFUSE_INIT_USER_(EMAIL|PASSWORD)=' infra/langfuse/.local/web.env
```

- 세션 화면의 나무에서 `query_budget_metric`을 누르고 **Metadata** 탭을 연다. `context_version`이 판이고 `context_definitions`가 계산에 쓴 정의의 `id@해시`다. 창이 좁으면 탭이 접히므로 넓게 연다.
- 왼쪽의 **Tracing**을 열고 위의 검색창에 `trace find`가 첫 줄에 찍은 글(`metadata.context_version:<판>`이나 `metadata.context_def_term_balance:<해시>`)을 넣고 Enter를 누른다. 그 판이나 정의를 쓴 스팬만 남고, 아래의 Total이 명령이 찍은 스팬 수의 합과 같다.

아래는 4절에서 정의를 바꾼 뒤의 세션과 그 판으로 찾은 화면이다.

![바꾼 판의 세션. 도구 호출의 Metadata에 판과 정의가 보인다](../../evals/demo/images/context-session.png)

![판으로 찾은 화면. 바꾼 판을 쓴 스팬만 남는다](../../evals/demo/images/context-search.png)

## 4. "잔액"의 뜻 바꾸기

정의 관리자가 "잔액"이 가리키는 지표를 가용 잔액(약정을 뺀다)에서 집행 잔액(약정을 빼지 않는다)으로 바꾼다. 여기서는 저장소의 파일 대신 사본을 고친다. 바뀌는 것은 **한 줄**이고 코드는 그대로다.

```sh
rm -rf infra/.local/demo-context && cp -R packages/context infra/.local/demo-context
sed 's/^    metric: available_balance$/    metric: execution_balance/' \
  packages/context/finance-budget/package.yaml > infra/.local/demo-context/finance-budget/package.yaml
diff packages/context/finance-budget/package.yaml infra/.local/demo-context/finance-budget/package.yaml
```

검사하고, 사본을 읽게 다시 띄운다. 띄울 때 쓴 명령을 다시 부르면 된다.

```sh
uv run --all-packages python -m aiagenthub_context check infra/.local/demo-context
V2=$(uv run --all-packages python -m aiagenthub_context check infra/.local/demo-context | sed 's/.*@//')
export CONTEXT_PACKAGES_DIR=infra/.local/demo-context
make up-langfuse
```

같은 질문을 새 세션에서 다시 묻는다.

```sh
uv run --all-packages python -m evals.demo.ask Q1 Q2
uv run --all-packages python -m evals.demo.ask Q5
uv run --all-packages python -m evals.demo.ask --changed Q8 Q8-2
```

| 질문 | 바꾸기 전 | 바꾼 뒤 |
|---|---|---|
| Q1 | 가용 잔액 19,150,000 | 집행 잔액 22,750,000 |
| Q2 | 11,700,000 / 7,950,000 / **-500,000** | 12,200,000 / 7,950,000 / **2,600,000** |
| Q5 | -100,000 | 2,100,000 |
| Q8-2 | M1의 도구로 가용 잔액 3,900,000 | 시맨틱 조회로 집행 잔액 3,900,000 |

- 도구 입력은 바꾸기 전과 글자까지 같다. 달라진 것은 풀린 지표와 값, 판이다.
- 영업3팀이 부족한 팀이었다가 아니게 된다. 같은 자료인데 기관이 정한 뜻이 다르기 때문이다.
- Q8의 첫 질문은 바꾼 뒤에도 M1의 도구 셋으로 답한다. 후속 질문 Q8-2("영업2팀은 얼마나 남았어?")는 바꾼 뒤에는 `query_budget_metric`으로 답한다. "남았"이 이제 집행 잔액을 뜻하는데 `get_budget_status`는 가용 잔액만 주기 때문이다. 이 칸은 약정이 0이라 금액은 같고 지표의 이름과 도구가 달라진다. `--changed`는 가짜 모델에 바꾼 판의 대본을 넣는다.
- **[실모델]** 바꾼 뒤에 모델이 "얼마나 남았어?"에 `get_budget_status`를 부르면 하네스가 그 호출을 게이트웨이로 보내지 않는다(ADR-T079-01). `tool.completed` 줄에 `not_provided`와 조회 도구를 쓰라는 고정 문구가 나오고, 모델은 `query_budget_metric`으로 다시 조회한다. 옛 뜻의 값(가용 잔액)이 답에 들어갈 길이 없다. 드물게 나는 일이라 시연에서 보이지 않을 수 있다. 모델이 이 문구를 따르는지는 실제 모델로 재지 않았다.
- **가짜 모델의 답(`message.assistant`)은 정해 둔 글이라 옛 값 그대로다. `tool.completed` 줄을 본다.** **[실모델]** 답의 글도 새 값과 "집행 잔액"으로 바뀐다.

## 5. 바꾼 뒤에도 옛 답의 근거 되찾기

```sh
S2=$(uv run --all-packages python -m evals.demo.ask Q1 | sed -n 's/^세션 //p'); echo "$S2"
sleep 10
uv run --all-packages python -m evals.demo.trace session "$S1" | grep 판 | sort -u
uv run --all-packages python -m evals.demo.trace session "$S2" | grep 판 | sort -u
uv run --all-packages python -m evals.demo.trace find "finance-budget@$V2"
```

- 두 세션의 판이 다르다. 앞 세션은 정의를 바꾼 뒤에도 앞의 판을 가리킨다.
- 새 판으로 찾으면 바꾼 뒤의 세션만 나온다.

판으로 그때의 패키지 내용을 되찾는다. "잔액"이 가리키는 지표가 판마다 다르다.

```sh
for v in "$V1" "$V2"; do
  infra/tools/compose.sh exec -T runtime python -m aiagenthub_db.context_package "$v" \
    | python3 -c 'import json, sys; print(json.load(sys.stdin)["terms"]["balance"]["metric"])'
done
```

`available_balance`와 `execution_balance`가 차례로 나온다. 함께 나오는 `finance-budget <시각>` 줄은 그 판을 처음 저장한 때다.

## 6. 내리기

```sh
infra/tools/compose.sh -f evals/demo/fake-model.yaml rm --stop --force fake-model
make down
unset MODEL_BASE_URL MODEL_NAME MODEL_API_KEY CONTEXT_PACKAGES_DIR
rm -rf infra/.local/demo-context
```

가짜 모델을 먼저 지워야 `make down`이 네트워크까지 지운다. 실제 모델이면 첫 줄은 건너뛴다. `CONTEXT_PACKAGES_DIR`을 지우지 않으면 다음에 띄울 때도 고친 사본을 읽는다. 데이터 볼륨은 남는다.

## 7. 같은 정의가 도구 경계에서 신청을 막는 것

잔액의 정의는 답에만 쓰이지 않는다. 도구 경계의 행동 계약이 같은 패키지의 지표로 전용 신청을 통과시키고 막는다. 대화 밖에서 전용 신청을 도구 경계에 직접 보내는 종단 시험 둘이 이것을 보인다. 시험 설정과 시험 키를 쓰는 구성을 따로 띄우고 끝나면 지운다. 모델은 쓰지 않는다. 6절에서 내린 뒤에 돌리고 `make e2e`와 함께 돌리지 않는다.

```sh
E2E_STAGE=1 scripts/e2e.sh \
  evals/e2e/control/test_ac_m3_07_action_contract.py::test_ac_m3_07_contract_decides_what_is_accepted \
  evals/e2e/contract/test_m3_policy.py::test_policy_refusal_differs_from_the_other_refusals
```

`2 passed`가 나오면 아래가 모두 맞은 것이다. 신청마다의 금액과 기대는 시험에만 적는다. 둘 다 `make e2e`와 CI가 돌리므로, 정책이나 정의가 바뀌어 어긋나면 거기서 드러난다.

| 보는 것 | 시험에서 찾을 곳 |
|---|---|
| 가용 잔액 안의 신청은 접수되어 승인을 기다린다 | 첫째 시험의 (가) |
| 가용 잔액보다 1원 많은 신청은 막힌다 | 첫째 시험의 (다) |
| 가용 잔액이 음수인 칸에서 보내는 신청은 막힌다 | 첫째 시험의 (라) |
| "잔액"의 뜻만 바꾸면 (라)는 그대로 막힌다. 계약은 말이 아니라 지표를 가리킨다 | 첫째 시험의 `rename_balance` 뒤 |
| 계약의 기준 지표까지 집행 잔액으로 바꾸면 (라)가 접수된다. 코드는 그대로다 | 첫째 시험의 `base_contract_on_execution` 뒤 |
| 전용 신청이 허용되지 않은 에이전트의 신청은 계약을 보기 전에 막힌다 | 둘째 시험의 `expense-baseline` |

대화로 신청해서 접수되고, 권한이 없거나 건당 한도를 넘어 막히고, 사람이 승인해 원장이 바뀌는 것은 `docs/prd/m3-demo.md`의 2, 3, 5절에서 화면으로 본다.
