# M2 검증 보고

- 날짜: 2026-12-30
- 작성: qa-engineer (T-053). 실제 모델이 필요한 기준은 T-054가 이어 적는다.
- 대상: `main`의 커밋 `5532ba5`

## 판정

**M2의 완료는 아직 판정하지 않는다.** 수용 기준 19개 가운데 가짜 모델과 진짜 Langfuse로 볼 수 있는 것은 모두 통과했다. 자동 기준 12개(AC-M2-01~12), 시연 기준 1개(AC-M2-13), AC-M2-19의 자동 쪽이다. 실제 모델이 필요한 것은 AC-M2-14~18과 AC-M2-19의 실모델 쪽이고 T-054가 판정한다. 실패한 기준은 없다.

여기까지로 말할 수 있는 것은 "정의를 고르고, 값을 계산하고, 신청을 막고, 근거를 남기는 경로가 돈다"까지다. 실제 모델이 그 정의로 맞게 답하는지는 이 보고가 아직 말하지 않는다.

## 돌린 것

새로 복제한 `main`(`.env`, 비밀, 가상 환경, 컨테이너, 볼륨이 없는 상태)에서 한 번씩 차례로 돌렸다. 클라우드 세션이다. 실패하거나 다시 돌린 것은 없다.

| 명령 | 요약 줄 | 걸린 시간 |
|---|---|---|
| `make check` | `1775 passed, 2 skipped, 358 deselected in 118.15s`, `== 결과: 통과` | 2분 3초 |
| `make check-integration` | `278 passed, 1857 deselected in 477.22s` | 8분 9초 |
| `make e2e` | `80 passed in 687.33s (0:11:27)` | 11분 29초 |

이 작업의 브랜치에서 더 돌린 것은 아래와 같다. 브랜치가 더한 것은 문서, 시연 도구, 종단 시험 하나뿐이라 나머지 종단 시험은 다시 돌리지 않았다.

| 명령 | 결과 |
|---|---|
| `make check` | `1780 passed, 2 skipped, 359 deselected in 114.10s`, `== 결과: 통과` |
| `scripts/e2e.sh evals/e2e/context/test_answer_values.py` | `1 passed in 40.35s` |
| `docs/prd/m2-demo.md` 1~7절의 명령을 문서에서 뽑아 차례로 실행 | 끝까지 돌았고 적힌 값과 같다. 가짜 모델이다 |

실제 모델은 부르지 않았다.

## 수용 기준

"시험"은 `evals/e2e/` 아래의 파일이다. 시험의 코드를 PRD 5절의 관찰과 하나씩 견주었고 빠진 관찰은 찾지 못했다. "시연"은 진짜 Langfuse를 띄운 시연에서도 본 것이다.

| 기준 | 결과 | 확인한 방법 |
|---|---|---|
| AC-M2-01 패키지 검사 | 통과 | `libs/context/tests/test_validate.py`. `make check`에 들어 있다. 시연 |
| AC-M2-02 뜻풀이가 모델에 닿는다 | 통과 | 시험 `context/test_ac_m2_02_marker.py` |
| AC-M2-03 질문에 맞는 정의만 넣는다 | 통과 | 시험 `context/test_ac_m2_03_selection.py` |
| AC-M2-04 정의 하나를 지운 것과 넣은 것 | 통과 | 시험 `context/test_ac_m2_04_definition_removed.py` |
| AC-M2-05 호출 한 번의 합계와 나눈 값 | 통과 | 시험 `context/test_ac_m2_05_one_call.py`, 시연 |
| AC-M2-06 합에서 계산한 집행률 | 통과 | 시험 `context/test_ac_m2_06_rate_of_sums.py`, 시연 |
| AC-M2-07 "잔액"의 뜻 바꾸기 | 통과 | 시험 `context/test_ac_m2_07_alias_changed.py`, 시연 |
| AC-M2-08 비목군 바꾸기 | 통과 | 시험 `context/test_ac_m2_08_group_changed.py` |
| AC-M2-09 정의되지 않음, 찾지 못함, 빠진 칸 | 통과 | 시험 `context/test_ac_m2_09_undefined_and_missing.py`, 시연(Q6, Q7) |
| AC-M2-10 행동 계약 | 통과 | 시험 `contract/test_ac_m2_10_transfer_contract.py`, 시연(신청 여섯) |
| AC-M2-11 트레이스의 정의와 판 | 통과 | 시험 `context/test_ac_m2_11_trace.py`, 시연 |
| AC-M2-12 두 판과 되찾기 | 통과 | 시험 `context/test_ac_m2_12_versions.py`, 시연 |
| AC-M2-13 진짜 Langfuse에서 찾기 | 통과 | 시연. 아래 "Langfuse에서 본 것" |
| AC-M2-14 실제 모델의 답(첫 판) | T-054가 판정 | |
| AC-M2-15 기준선 구성의 답 | T-054가 판정 | |
| AC-M2-16 실제 모델의 답(바꾼 판) | T-054가 판정 | |
| AC-M2-17 정의에 없는 말 | T-054가 판정 | |
| AC-M2-18 형식 규칙의 기록 | T-054가 판정 | |
| AC-M2-19 M1의 자동 기준 13개 | 통과 | 시험 `main_path/`(AC-01~04, 06, 10), `failure_boundary/`(AC-07~09, 12, 13, 15, 16). 넓힌 AC-16은 `test_ac16_secrets.py` |
| AC-M2-19 M1의 실모델 기준 3개(AC-05, 11, 14) | T-054가 판정 | |

## 실제 모델로 돌린 것

(T-054가 채운다)

## 메운 빈 곳

PRD 4.7절의 표에는 질문 여덟 개의 값이 판마다 적혀 있는데, 진짜 원장에서 두 판의 값을 모두 종단으로 견주는 시험이 없었다. 기준마다 필요한 질문만 보았기 때문이다. `evals/e2e/context/test_answer_values.py`가 표의 모든 질문을 두 판에서 묻고 도구가 준 값을 견준다. 바꾼 판에서도 M1의 질문(Q8)의 값이 그대로인 것까지 본다.

## Langfuse에서 본 것

`make up-langfuse`로 Langfuse 4.106.0을 띄우고 하네스가 실제로 보낸 스팬을 보았다. "잔액"이 가용 잔액인 판(`e6946437ec71…`)에서 일곱 세션, 집행 잔액인 판(`e09dff4fe9f1…`)에서 세 세션을 만들었다.

- **화면에 보인다.** 두 세션의 도구 호출을 열면 Metadata 탭에 `context_version`(판), `context_definitions`(정의의 `id@해시`), 정의마다의 `context_def_…`가 있다. "잔액"의 정의는 앞 세션이 `dca3ebf11989`, 뒤 세션이 `ac740da99dda`다.
- **판과 정의로 찾아진다.** 화면의 검색창에 넣은 결과와 API로 센 결과(`evals/demo/trace.py`)가 같다.

| 검색창에 넣은 것 | 화면의 Total | API의 스팬 |
|---|---|---|
| `metadata.context_version:<첫 판>` | 44 | 일곱 세션, 44 |
| `metadata.context_version:<바꾼 판>` | 16 | 세 세션, 16 |
| `metadata.context_def_term_balance:dca3ebf11989` | 19 | 다섯 세션, 19 |

- 정의를 바꾼 뒤에도 앞 세션은 앞의 판을 가리킨다. 판으로 되찾은 패키지에서 "잔액"은 각각 `available_balance`, `execution_balance`다.

![바꾼 판의 세션](../../evals/demo/images/context-session.png)

![바꾼 판으로 찾은 화면](../../evals/demo/images/context-search.png)

그림은 가짜 모델로 만든 세션이다.

## 설계가 확인하지 못했다고 적은 것

`docs/architecture/m2.md` 10절의 "확인하지 못한 것"이 지금 어떤지의 표다.

| 10절의 항목 | 지금 | 근거 |
|---|---|---|
| 식의 해석기, 이름 풀기, 판의 계산이 계약대로 되는가 | 확인 | T-041~T-044의 시험, 종단은 T-048 |
| PRD 4.7절의 값이 원장에서 나오는가 | 확인 | T-042, T-048, 이 작업의 `test_answer_values.py` |
| 검사 서비스가 원장에 묻는 시간이 4초 안인가 | 확인 | `make e2e`에서 원장에 묻는 판정의 중앙값 25ms, 최대 66ms. T-049가 잰 최대는 95ms. 부하를 건 것은 아니다 |
| `grpcio`가 끌고 오는 구성품의 라이선스 | 확인 | T-036. 모두 허용 목록 안이다 |
| 하네스가 보낸 `context_version`을 Langfuse에서 찾을 수 있는가 | 확인 | 위의 "Langfuse에서 본 것" |
| 판으로 되찾는 명령이 `runtime` 컨테이너에서 도는가 | 확인 | T-047, T-048, 시연 5절 |
| 실제 모델이 시맨틱 조회를 맞게 부르는가, "잔액"을 그대로 넘기는가 | 일부. T-054가 판정 | T-051, T-068, T-076의 결과 파일(`evals/real_model/results/`) |
| 고르기가 실제 사용자의 말을 얼마나 잡는가 | 남음 | 별칭은 PRD의 질문에 맞춘 것이다. 실제 사용자의 질문이 없다 |
| agentgateway를 올렸을 때도 같은가 | 남음 | 1.8.1에서만 보았다. 올릴 때 본다 |
| MCP 서버가 둘 이상일 때의 도구 이름 | 남음 | 지금은 하나다. 더할 때 본다 |
| 게이트웨이 설정을 되돌린 직후의 어긋남 | 남음 | `contracts/gateway/README.md`의 "남는 틈" |
| 묶음 요청, 겹친 키, 내려간 검사 서비스 | 확인 | T-045. 진짜 검사 서비스와 원장을 붙인 것은 T-049(`contract/test_contract_check_edges.py`) |

## 찾은 것

수용 기준을 실패로 만드는 것은 없었다. 틈 하나를 제안으로 남겼다.

- **"잔액"의 뜻을 바꾼 뒤에도 M1의 도구는 가용 잔액만 준다.** 실제 모델이 바꾼 판의 Q5에 시맨틱 조회 대신 `get_budget_status`를 부르면 옛 뜻의 값으로 답한다. T-076까지의 기록에서 23번에 1번이다. 자동 시험은 가짜 모델이 정해 둔 도구를 부르므로 잡지 못한다. `docs/backlog/inbox/T-053-balance-question-answered-by-m1-tool.md`
- 확인된 것을 설계와 계약의 글에 반영하는 일은 `docs/backlog/inbox/T-053-write-back-verified-items.md`에 있다.

## 확인하지 못한 것

- 시연 절차를 실제 모델로 따라 하는 것. T-054가 한다.
- 클라우드 세션 밖의 컴퓨터에서 `.env`에 키를 넣고 `make up`만으로 실제 모델에 닿는지. 에이전트는 키의 값이 없어 돌릴 수 없고, 사람이 돌린 결과도 받지 못했다. 명령은 `docs/backlog/T-053-m2-verification.md`의 "참고"에 있다.
- macOS의 Docker Desktop, arm64, 외부망을 끊은 상태
- base64로 바뀐 비밀과 진짜 Langfuse의 저장소 안. AC-16의 시험은 여기를 찾지 않는다.
