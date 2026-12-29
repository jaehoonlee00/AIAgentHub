# ADR-T013-01: 하네스의 모델은 제공자 이름을 aiagenthub로 알리고, 대화 요약과 큰 결과 옮기기는 쓰지 않는다

- 상태: 확정
- 날짜: 2026-12-29
- 결정자: architect (backend-dev 제안)
- 수준: L1

## 맥락

ADR-T004-03은 하네스 프로필을 모델 객체가 알려 주는 제공자 이름(`openai`)으로 등록하라고 했다. deepagents에는 `openai:gpt-5.3-codex` 같은 이름의 내장 프로필이 있고, 등록한 프로필과 합쳐진다. `MODEL_NAME`이 그 이름이면 지침이 덧붙고, 게이트웨이를 거치지 않는 도구 `write_todos`가 모델에게 나간다.

Deep Agents의 대화 요약은 먼저 미들웨어를 거쳐 모델을 부르지만, 실패하면 그 예외를 삼키고 모델을 따로 다시 부른다. 이 호출은 모델의 예외를 바꾸고 호출 수를 세는 미들웨어를 거치지 않아, 원래 예외가 체크포인터에 닿을 수 있다. `contracts/harness/README.md`의 5번을 지킬 수 없다(deepagents 0.7.58에서 확인).

## 결정

- `ChatOpenAI`를 상속해 제공자 이름만 `aiagenthub`로 바꾸고, 프로필은 `aiagenthub:<MODEL_NAME>`으로 등록한다. 어떤 모델 이름을 써도 지침과 도구가 에이전트 정의와 같다.
- `SummarizationMiddleware`를 뺀다. 대화가 모델의 한도를 넘으면 실행은 `model_error`로 끝난다. 긴 대화가 체크포인트에 남으므로 재개나 후속 질문도 같은 이유로 실패할 것이고, 새 세션을 열어야 한다(코드로 추정했고 돌려 보지는 않았다).
- 큰 도구 결과와 질문을 파일로 옮기는 기능(`FilesystemMiddleware`)도 끈다. 옮긴 글을 읽을 `read_file`이 없다.

## 버린 대안

- `openai`로 등록하고 알려진 내장 프로필을 하나씩 지우기: deepagents를 올릴 때마다 새 이름을 찾아야 한다.
- 요약을 남기고 모델 객체 안에서 예외를 바꾸기: 요약이 지운 대화는 저장한 파일을 보라고 안내하는데 읽을 도구를 뺐다.

## 따를 것

- deepagents를 올리면 `services/harness/tests/test_run.py`의 `test_model_request_matches_the_definition`과 `test_long_conversation_reaches_the_model_unchanged`를 확인한다. 제공자 이름은 비공개 메서드 `_get_ls_params`를 덮어써서 바꾸므로 깨질 수 있다.
- 긴 대화가 필요한 마일스톤에서는 요약을 다시 넣을 방법을 먼저 정한다. 요약 호출도 호출 수와 트레이스에 들어가야 한다.
- 오픈웨이트 모델에 맞춘 내장 프로필(Kimi, Nemotron)도 적용되지 않는다. 필요하면 하네스에서 직접 등록한다.
