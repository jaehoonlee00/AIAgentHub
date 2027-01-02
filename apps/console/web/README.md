# 콘솔의 화면

약속은 `contracts/console/README.md`의 "화면이 지킬 것", "상태와 글", "화면의 파일"에 있고, 재료와 판을 고른 까닭은 ADR-T128-07에 있다. 지금은 빈 화면 하나다. 공통 부분과 대화는 T-137이 만든다.

Node 22가 필요하다. CI의 판은 `.node-version`이다. Node는 만들 때와 검사할 때만 쓰고 도는 이미지에는 없다.

| 명령 | 도는 것 |
|---|---|
| `npm ci` | 잠금 파일의 꾸러미를 받는다. `.npmrc`가 설치 스크립트를 끈다 |
| `npm run types`, `lint`, `test`, `build` | 형 검사, 린트와 형식, 단위 시험, 만들기(`dist/`) |
| `npm run format` | 형식과 고칠 수 있는 린트를 고친다 |
| `npm run dev` | 고치면서 본다 |

- 모두 `make check`가 `scripts/check-console-web.sh`로 돌린다. 꾸러미의 라이선스와 만든 파일의 꼴도 거기서 본다.
- 바깥에 닿지 못하는 곳에서는 `NPM_REGISTRY_URL`에 내부 저장소의 주소를 주고 `make check`를 부른다.
- 꾸러미를 더하려면 까닭을 ADR로 남긴다. `npm install --save-dev 이름@판`으로 더하면 판이 그대로 고정된다.
- 실려 나가는 꾸러미의 고지문은 `licenses.ts`가 모아 `assets/`에 함께 낸다.
