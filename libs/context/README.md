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
    for name, count in exc.report.problem_counts().items():
        log("context.invalid", package=name, problems=count)
    raise
for package in packages.values():
    log("context.loaded", package=package.id, version=package.version)
```

- 검사 명령과 같은 코드다. 도구 파일을 보는 규칙 7의 (가)만 하지 않는다.
- 틀린 곳의 내용(`exc.report.problems`)은 로그에 넣지 않는다. 수만 넣는다. 디렉터리 이름(`name`)도 파일 시스템에서 온 글이다.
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

## 계약의 사본

`src/aiagenthub_context/package.schema.json`과 `bindings.json`은 `contracts/context/`의 사본이다. 계약을 고치면 사본도 같은 PR에서 고친다. `tests/test_copies.py`가 같은지 본다.

## 계약에 없는데 이 코드가 정한 것

- 형식(스키마)이 틀린 패키지는 거기서 멈추고 나머지 규칙을 보지 않는다.
- 여는 괄호(`[`, `{`)가 64겹보다 깊게 열린 파일은 읽지 않는다. PyYAML이 깊게 겹친 흐름 꼴을 깊이의 제곱 시간으로 읽어서, 256KB 안에서도 검사와 서비스의 시작이 몇 분 멈출 수 있다. 글자만 세므로 따옴표와 주석 안의 닫지 않은 괄호도 센다.
- 규칙 6은 서로 다른 정의 사이의 겹침만 본다. 한 정의의 `label`과 `aliases`가 같은 것은 보지 않는다. 축의 값끼리 맞추는 꼴로 같아지는 것(`Dev팀`과 `dev팀`)은 겹침으로 본다.
- 규칙 8의 "지표를 모두"는 `tool_outputs`의 모든 도구가 가리키는 지표를 합친 것으로 본다.
- 정수는 십진수만 받는다. 18자리까지다. `0x10`, `017`, `1_000`, `1:30`처럼 YAML이 정수로 읽지만 리뷰어가 본 글과 읽힌 값이 달라 보이는 꼴은 받지 않는다.
- 규칙 1의 글자에 홀로 선 대리 문자(범주 Cs)를 더했다. UTF-8로 쓸 수 없어 표준 꼴과 판을 만들 수 없다.
- `package.yaml`은 보통 파일만 읽는다(FIFO, 장치는 틀린 패키지다). 심볼릭 링크는 따라간다.
- 패키지 하나를 읽다 예상 밖의 예외가 나면 그 패키지의 틀린 곳 하나로 바꾼다. 이유에는 예외의 종류만 적는다.
