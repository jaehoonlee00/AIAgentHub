---
id: T-131
title: 콘솔의 뼈대와 검사, CI의 Node와 브라우저
role: platform-dev
status: done
phase: 4
milestone: M4
depends_on: [T-129]
owns: [apps/console/, pyproject.toml, uv.lock, scripts/, .github/, Makefile, infra/images/python.Dockerfile.dockerignore, evals/e2e/browser/]
---

## 목표

콘솔의 서버(T-136)와 화면(T-137)이 바로 시작할 수 있는 빈 묶음 둘과 그 검사를 만든다. **M4에서 가장 긴 줄의 맨 앞이다. 맨 먼저 병합한다.** 재료와 판은 `docs/decisions/ADR-T128-07-frontend-materials.md`가 정했다.

## 산출물

1. **먼저 볼 것.** GitHub CI의 실행기에서 `npm ci`가 되는지, 파이썬 Playwright의 Chromium이 받아지고 뜨는지를 작은 PR 커밋으로 확인한다. 나머지를 만들기 전에 한다. 브라우저를 받지 못하면 거기서 멈추고 조정자에게 알린다. 브라우저 기준을 CI에서 돌릴 길을 `architect`가 다시 정해야 한다.
2. `apps/console/server/`: 파이썬 묶음의 선언과, 뜨기만 하는 최소의 코드와 시험. 워크스페이스에 넣고 `scripts/tests/test_workspace.py`에 더한다. 의존성은 이미 잠금 파일에 있는 starlette, uvicorn, httpx다.
3. `apps/console/web/`: `package.json`, `package-lock.json`, Vite, TypeScript, Biome, Vitest의 설정, 빈 화면 하나와 시험 하나. 빌드의 결과는 `contracts/console/README.md`의 "화면의 파일"의 꼴이다(`index.html`과 한 층의 `assets/`, 인라인 없음).
4. `make check`에 화면의 형 검사, 린트, 단위 시험, 만들기와 **npm 꾸러미의 라이선스 검사**를 더한다. 검사는 잠금 파일의 모든 꾸러미를 `docs/02-decision-policy.md`의 허용 목록과 견준다(밑그림은 `docs/spikes/console-min/materials/licenses.cjs`). `npm ci --ignore-scripts`로만 받는다. Node가 없거나 판이 다르면 건너뛰지 않고 무엇이 없는지 말하고 실패한다.
5. CI: Node의 판을 고정해 넣고, 종단 시험의 작업에서 Chromium을 받게 한다. 브라우저를 띄우는 시험 하나를 `evals/e2e/browser/`에 두어 CI의 종단 시험에서 도는 것을 본다. 클라우드 세션에서는 미리 깔린 `/opt/pw-browsers/chromium`을 쓰는 길도 그 시험이 정한다.
6. 시험용 `playwright`는 루트의 개발 의존성에 둔다. `evals/pyproject.toml`에 두면 종단 시험의 이미지에 들어간다.

## 완료 기준

- `make check`가 형이 틀린 화면 코드, 깨진 화면 시험, 허용 목록 밖의 라이선스가 든 잠금 파일에서 각각 실패한다(사본에서 본다).
- CI에서 `npm ci`, 화면의 검사, 브라우저를 띄우는 시험이 통과했다. 더해진 시간을 "결과"에 적는다. `check-basic`의 시간 제한(10분)에 여유가 있는지 본다.
- 지금 있는 이미지가 그대로 만들어진다. 워크스페이스에 구성원을 더하면 `infra/images/python.Dockerfile.dockerignore`에도 그 `pyproject.toml`이 있어야 한다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. `code-reviewer`와 `security-reviewer`(CI, `apps/console/server/`) 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-21(화면의 재료를 모두 안에서 준다).
- 콘솔의 이미지(`infra/images/console.Dockerfile`)는 T-141이 만든다.
- 클라우드 세션에서는 `npm` 저장소가 열려 있고 `cdn.playwright.dev`는 403이다(T-127). 브라우저를 받는 것은 CI에서만 확인된다.
- `typescript-eslint`는 TypeScript 7과 함께 설치되지 않는다. 린트는 Biome이다.

## 결과

- **CI에서 된다.** 실행기(ubuntu-26.04)에서 `npm ci` 2.8초, 시험용 Chromium(headless shell 161) 받기 4.2초, 띄워 한 쪽 열기 1.0초였다(PR 144의 첫 커밋, 확인용 워크플로. 지웠다).
- `apps/console/server/`는 `/healthz`만 답하는 `aiagenthub_console`이고, `apps/console/web/`는 빈 화면 하나와 시험 하나다. 만든 파일을 계약의 CSP를 붙여 브라우저로 열어 보았고 막힌 것이 없었다.
- `make check`가 `scripts/check-console-web.sh`를 부른다. 라이선스를 내려받기 전에 보고, `npm ci`, 형 검사, 린트, 단위 시험, 만들기, 만든 파일의 꼴의 차례다. 세션에서 4초쯤이다. 사본에서 형이 틀린 코드, 깨진 시험, 허용 목록 밖의 라이선스, `dangerouslySetInnerHTML`을 각각 넣어 `make check`가 실패하는 것을 보았다(파이썬 쪽 검사는 건너뛰게 했다).
- 허용 목록의 원본은 `docs/02-decision-policy.md`다. 검사에 든 목록이 그 글과 다르면 시험이 실패한다. 라이선스의 값은 잠금 파일에 적힌 것이고 꾸러미 안의 글과 견주지 않는다.
- Node는 22면 된다. CI의 판은 `apps/console/web/.node-version`(22.24.0)이다.
- 더해지는 시간: `check-basic`에 Node 준비까지 10초 안쪽, 종단 시험의 몫마다 브라우저를 받는 4초쯤(첫 커밋에서 잰 것으로 어림). `check-basic`은 앞의 두 PR에서 221초와 250초라 제한 10분에 여유가 있다. 병합하는 커밋의 시간은 PR 144의 댓글에 있다.
- 화면에 실려 나가는 꾸러미(React 등 셋)의 고지문을 `assets/licenses-해시.txt`로 함께 낸다. 콘솔의 서버(T-136)가 `.txt`도 준다.
- 브라우저 시험은 아직 구성을 쓰지 않고 콘솔의 서버를 프로세스로 띄워 연다. T-142가 바꾼다.
- 파이썬 이미지 두 단계가 그대로 만들어진다.
