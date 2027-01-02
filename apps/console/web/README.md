# 콘솔의 화면

약속은 `contracts/console/README.md`의 "화면이 지킬 것", "상태와 글", "화면의 파일"에 있고, 재료와 판을 고른 까닭은 ADR-T128-07에 있다. 

Node 22가 필요하다. CI의 판은 `.node-version`이다. Node는 만들 때와 검사할 때만 쓰고 도는 이미지에는 없다.

| 명령 | 도는 것 |
|---|---|
| `npm ci` | 잠금 파일의 꾸러미를 받는다. `.npmrc`가 설치 스크립트를 끈다 |
| `npm run types`, `lint`, `test`, `build` | 형 검사, 린트와 형식, 단위 시험, 만들기(`dist/`) |
| `npm run format` | 형식과 고칠 수 있는 린트를 고친다 |
| `npm run fake` | 만든 것을 가짜 서버에 붙여 브라우저로 본다(`fake/README.md`) |

- 모두 `make check`가 `scripts/check-console-web.sh`로 돌린다. 꾸러미의 라이선스와 만든 파일의 꼴도 거기서 본다.
- 바깥에 닿지 못하는 곳에서는 `NPM_REGISTRY_URL`에 내부 저장소의 주소를 주고 `make check`를 부른다.
- 꾸러미를 더하려면 까닭을 ADR로 남긴다. `npm install --save-dev 이름@판`으로 더하면 판이 그대로 고정된다.
- 실려 나가는 꾸러미의 고지문은 `licenses.ts`가 모아 `assets/`에 함께 낸다.

## 어디에 무엇이 있나

| 경로 | 내용 |
|---|---|
| `src/App.tsx` | 화면의 이동, 로그인한 사람의 이름, 로그아웃, 내용을 지운 뒤의 화면 |
| `src/shared/` | 화면이 함께 쓰는 것(아래) |
| `src/chat/` | 대화의 목록과 대화 하나 |
| `src/approvals/` | 승인함. `Approvals`에 `requestId`가 있으면 그 신청 하나다 |
| `src/trail/` | 처리 기록. `Trail`에 `requestId`가 온다 |

화면을 만들 때 쓰는 것:

- **믿지 않는 글은 `Untrusted`로만 그린다.** 서비스가 준 글자는 부서와 사람의 이름까지 모두 이것이다. `innerHTML` 같은 것은 `src/rules.test.ts`가 막는다.
- **상태와 글은 `states.ts`에서만 정한다.** 값을 넣으면 `State`가 나오고 `StateView`(글까지)나 `StateLabel`(이름만)로 그린다. 시각은 `Time`으로 그린다. 모르는 값은 스스로 "알 수 없는 상태"가 된다.
- **서버는 `useOpen().server`로만 부른다.** 조회는 `useReading`이 읽어 둔다. 바꾸는 요청의 답이 `unknown`이면 결과를 모르는 것이다. 다시 보내지 말고 지금의 상태를 읽는 단추를 준다. `ended`면 화면이 이미 지워지고 있으니 아무것도 하지 않는다.
- 주소에 번호를 넣기 전에 `isRequestId`, `isSessionId`로 본다. 콘솔 안의 이동은 `Link`다.
- 내용을 모듈의 변수나 브라우저의 저장소에 두지 않는다. 로그인이 바뀌면 부품의 상태만 버려진다.
