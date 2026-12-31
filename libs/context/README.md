# aiagenthub_context

컨텍스트 패키지(`packages/context/<id>/package.yaml`)를 읽고, 검사하고, 판과 해시를 계산하고, 이름을 풀고, 정의를 고르고, 식을 계산하는 라이브러리다. 하네스, 원장 MCP 서버, 검사 서비스, 검사 명령이 함께 쓴다. 약속은 `contracts/context/`에 있고, 이 문서는 쓰는 법만 적는다.

파일만 읽는다. DB, 네트워크, 모델을 부르지 않는다. 식은 좁은 문법의 해석기(`formula.py`)로만 읽고 `eval`을 쓰지 않는다.

## 검사 명령

```
python -m aiagenthub_context check [디렉터리] [--tools-dir 디렉터리]
```

디렉터리를 빼면 `packages/context`, `--tools-dir`을 빼면 `contracts/tools`다. `make check`가 돌린다(`scripts/code-checks.sh`).

| 끝나는 코드 | 때 | 내는 것 |
|---|---|---|
| 0 | 패키지가 하나 이상 있고 모두 맞다 | 표준 출력에 패키지마다 `<id>@<판>` |
| 1 | 틀린 패키지가 있다 | 표준 출력에 틀린 곳마다 `<디렉터리 이름>/package.yaml: <자리>: <이유>` |
| 2 | 검사할 수 없다(디렉터리가 없거나 읽을 수 없다, 패키지가 하나도 없다) | 표준 오류에 무엇이 없는지 한 줄 |

## 서비스가 시작할 때

```python
from aiagenthub_context import ContextDirectoryError, InvalidPackagesError, load_packages

try:
    packages = load_packages(settings.context_packages_dir)  # {id: Package}
except ContextDirectoryError:        # CONTEXT_PACKAGES_DIR의 config.invalid
    ...
except InvalidPackagesError as exc:  # 패키지마다 context.invalid
    for fields in exc.report.invalid_fields():
        log("context.invalid", **fields)  # package, problems, 있으면 error_type
    raise
for package in packages.values():
    log("context.loaded", package=package.id, version=package.version)
```

- 검사 명령과 같은 코드다. 도구 파일을 보는 규칙 7의 (가)만 하지 않는다.
- 틀린 곳의 내용(`exc.report.problems`)은 로그에 넣지 않는다. `invalid_fields()`가 내주는 것만 넣는다. 패키지마다 `package`(디렉터리 이름), `problems`(틀린 곳의 수)이고, 읽다 예상 밖의 예외가 난 패키지에는 `error_type`(그 예외의 클래스 이름)이 더 있다. 디렉터리 이름도 파일 시스템에서 온 글이다.
- `resolve_*`에는 글만 준다. 모델이 보낸 입력은 도구의 입력 스키마로 먼저 본다.
- `package.content`가 `app.context_packages.content`에 넣을 표준 꼴이고 `package.version`이 판이다.
- 원장 MCP 서버는 `CONTEXT_PACKAGE`의 패키지가 `tool_output_metrics(default_bindings())`의 지표를 모두 갖는지 따로 본다(규칙 8의 뒷부분).

## Package

| 하는 일 | 함수 |
|---|---|
| 정의의 해시, 기록에 적는 꼴 | `definition_hash(ref)`, `stamp(ref)`는 `<id>@<해시>`. `refs()`, `has(ref)`, `definition(ref)` |
| 이름 풀기 | `resolve_metric(name)`, `resolve_organization(name)`, `resolve_expense_scope(name)`, `resolve_period(name 또는 None)`. 맞는 이름이 없으면 `None`("정의되지 않음") |
| 계산 | `base_metrics(key)`로 읽을 기초 지표를 알고, 범위 안에서 **더한** 값을 `compute(key, {기초 지표의 키: 합계})`에 준다. 0으로 나누게 되면 `None`(`not_computable`) |
| 축의 값(조항이 글자 그대로 견주는 것) | `dimension_values("department")` |
| 도구의 계약 | `contract_for_tool(tool)`은 `(계약의 키, 내용)`. 조항의 id는 `contract.<계약의 키>.<조항의 key>` |

- `resolve_metric`의 결과는 `.ref`(`metric.<키>`)와, 말로 받았을 때의 `.via`(`term.<키>`)를 갖는다. 범위와 기간의 결과는 묶음이나 정의된 기간으로 받았을 때 `.ref`가 있다.
- `compute`의 결과 `MetricValue`는 `as_number()`로 JSON에 넣는다(krw는 정수, percent는 정한 소수 자리). 부서별 값을 평균하지 않는다. 나눠 볼 때는 줄마다 그 줄의 합계로 `compute`를 다시 부른다.
- `doc`은 고치지 않는다.

## 고르기와 모델에게 줄 글

```python
from aiagenthub_context import select

chosen = select(package, always=agent.context.always, user_messages=[...])
chosen.text    # 지침 뒤에 붙일 글. 고른 정의가 없으면 ""이고 붙이지 않는다
chosen.stamps  # 스팬에 적을 <id>@<해시>의 목록
```

- `user_messages`에는 그 세션의 사용자 메시지만 준다. 모델의 답과 도구 결과는 주지 않는다.
- `always`에 패키지에 없는 id나 조항의 id가 있으면 `UnknownDefinitionError`다(`agent_definition_invalid`). 실행을 시작할 때 `package.has(ref)`로 먼저 볼 수 있다.
- 글에는 `source`, 계약, 키로 적은 식이 들지 않는다.
- 메시지에서 이름을 찾는 일은 `mentions(package, message)`가 한다. 더 긴 이름에 덮인 이름은 나온 것으로 보지 않는다(계약의 "이름의 자리").

## 물은 지표와 대화의 조회 조건

```python
from aiagenthub_context import asked_metrics, conversation_scope, metric_arguments, tool_outputs

asked_metrics(package, user_messages)       # 사용자가 물은 지표의 id. 없으면 비어 있다
conversation_scope(package, user_messages)  # 용어 정의 뒤에 붙일 글. 붙이지 않을 때는 ""
conversation_scope(package, user_messages, transfer_arguments()["request_budget_transfer"])
metric_arguments()                          # {"query_budget_metric": "metric"}. bindings.json의 것
tool_outputs()                              # 도구마다 그 도구가 주는 지표의 id. bindings.json의 것
```

- 규칙은 계약의 "물은 지표"와 "대화의 조회 조건"에 있다(ADR-T066-01, ADR-T074-01). 하네스가 도구 호출의 지표를 `package.resolve_metric`으로 풀어 `asked_metrics`와 견준다.
- `tool_outputs()`의 값은 `asked_metrics`와 같은 꼴(`metric.<키>`)이다. 하네스가 물은 지표가 모두 그 도구가 주는 지표에 드는지 견준다(ADR-T079-01). `tool_output_metrics`는 모든 도구의 지표를 합친 키의 목록이고 검사가 쓴다.
- 낱말을 코드에 적지 않는다. 이름은 모두 패키지의 것이고, 조회 조건의 글에 드는 것도 패키지의 글과 연도, 분기의 숫자뿐이다.
- 지표의 말 줄에는 도구가 지표로 푸는 이름만 적는다. 풀리지 않는 말("부족")은 `uses`를 따라가 처음 닿는 풀리는 이름("잔액")으로 바꿔 적는다.
- "작년" 같은 말은 패키지의 `relative_years`가 정하고(`package.relative_years()`, 자리는 `year_words(package, message)`), 대화에서 숫자로 말한 해에서 셈해 연도의 줄에 적는다. 오늘의 날짜는 쓰지 않는다. 이 말은 정의가 아니라서 `refs()`, 이름 풀기, 고르기에 들지 않는다. 검사는 규칙 9가 한다.
- 전용 신청의 문장에서 보내는 부서와 받는 부서를 가리는 말은 패키지의 `transfer_words`가 정한다(`package.transfer_words()`). `conversation_scope`에 두 부서를 받는 도구의 입력 이름(`transfer_arguments()`의 값, `bindings.json`의 것)을 주면, 가려지고 문장의 낱말이 모두 패키지가 아는 낱말일 때만 글의 맨 끝에 "전용 신청의 부서" 줄을 붙인다(ADR-T114-01). 주지 않으면 글은 전과 같다. 이 말도 정의가 아니다. 검사는 규칙 10이 한다.

## 계약의 사본

`src/aiagenthub_context/package.schema.json`과 `bindings.json`은 `contracts/context/`의 사본이다. 계약을 고치면 사본도 같은 PR에서 고친다. `tests/test_copies.py`가 같은지 본다.

## 계약에 있는 제한

파일을 읽는 제한과 검사 규칙의 읽는 법은 계약(`contracts/context/README.md`)에 있다. 여기에 다시 적지 않는다.

- "파일": 십진수 18자리까지의 정수, 64겹까지의 괄호, 보통 파일과 심볼릭 링크. 링크가 다른 파일을 가리킬 때 검사 명령의 출력에 무엇이 나오는지도 거기에 있다(맨 위의 값이 객체가 아니면 값을 싣지 않는다).
- "검사"의 규칙 1: 막는 "보이지 않는 글자"의 표, 그리고 파일 읽기, 형식, 나머지 규칙의 순서와 앞에서 틀리면 멈추는 것. 표의 코드 포인트는 `yamlio.py`의 `_BAD_RANGES`와 같고 `tests/test_yamlio.py`가 계약의 표와 견준다. 표를 고치면 코드도 같은 PR에서 고친다.
- 규칙 6과 8의 읽는 법(한 정의 안의 이름, `tool_outputs`의 모든 도구).

## 계약에 없는데 이 코드가 정한 것

- 패키지 하나를 읽다 예상 밖의 예외가 나면 그 패키지의 틀린 곳 하나로 바꾼다. 이유에는 예외의 종류만 적는다.
- `0o17`은 정수가 아니라 글로 읽힌다(PyYAML은 YAML 1.1이라 8진수를 `017`로만 안다). 정수 자리에 쓰면 형식에서 틀린다.
- 보통 파일인지는 파일을 연 뒤에 연 것으로 본다. 경로를 보고 나서 여는 사이에 FIFO로 바뀌어도 읽기가 멈추지 않는다. 디렉터리와 장치도 열었다가 바로 닫는다.
- 도구의 계약이 다른 패키지와 겹쳐 틀린 패키지도 자기의 다른 도구는 차지한다(규칙 7의 나). 뒤의 패키지가 그 도구의 계약을 가지면 함께 틀린 패키지로 나온다.
- 틀린 키는 자리의 이름으로 쓰지 않는다. 보이지 않는 글자가 있거나 NFC가 아닌 키는 `<객체의 자리>의 키 (N번째 줄)`로 알리고 그 아래는 보지 않는다.
- `validate_document`에 값을 직접 주어도 글과 키의 글자, NFC를 본다. 겹친 키와 정수의 꼴은 파일을 읽을 때만 볼 수 있다. 글자나 NFC가 틀리면 파일을 읽을 때처럼 거기서 멈추고 형식을 보지 않는다.
