---
id: T-104
title: 단계 2(로그인과 금고)의 계약 굳히기
role: architect
status: done
phase: 2
milestone: M3
depends_on: [T-092, T-093, T-095]
owns: [contracts/, docs/architecture/m3.md, docs/decisions/, docs/spikes/]
---

## 목표

ADR-T083-08(임시)의 방향을 돌려 본 뒤 계약으로 굳힌다. 단계 2의 구현 작업(T-105~T-108)이 따를 계약이 여기서 나온다. 단계 1의 구현이 병합된 뒤에 한다. 바뀌는 자리(신원을 얻는 한 곳, 접속 주소를 얻는 한 곳)가 코드로 드러난 뒤라야 계약이 헛돌지 않는다. **단계 1의 종단 시험과 검증(T-097~T-103)과 함께 돈다.** 계약과 문서만 고치므로 검증의 대상을 건드리지 않는다.

## 산출물

- 세션 안에서 Keycloak 26.8.4와 OpenBao 2.7.4를 손으로 띄워 확인한다(T-082처럼. 구성에 넣는 일이 아니다. 이미지는 공식 이미지 그대로. ADR-0016). 토큰의 대상(`aud`, `azp`)과 역할, 책임지는 부서를 싣는 클레임의 이름. OpenBao가 정해 둔 역할의 비밀번호를 바꾼 뒤 서비스가 다시 읽어 붙는 것. 서비스마다 다른 금고 토큰으로 자기 역할의 자격증명만 읽히는 것.
- `contracts/`: 도구 토큰의 선택 클레임(`roles`, `owns`), 진입 API와 승인 창구의 인증과 오류 코드, `IDENTITY_MODE`(없거나 모르는 값이면 뜨지 않는다), 금고에서 읽는 변수와 `credentials_unavailable`, 구성의 네트워크, 게이트웨이가 클레임을 검사 서비스에 넘기는 설정(기준 설정을 바꿔야 하면 바뀔 판을 `contracts/pending/gateway/reference-config.yaml`에 둔다. `contracts/pending/`은 T-094가 마지막 파일을 옮기면서 지웠으므로 새로 만든다. `docs/03-workflow.md`의 "계약 먼저". 제자리의 `contracts/gateway/reference-config.yaml`은 구현과 한 PR에서만 바뀐다).
- ADR-T083-08을 확정으로 바꾸거나 새 ADR로 갈음한다. `docs/architecture/m3.md`의 단계 2를 계약에 맞춘다. `m3.md`의 `contracts/pending/` 경로는 T-094가 제자리의 것으로 고쳤다(남은 것은 "설계할 때는 …에 있었다"는 지난 일의 말이다).
- 검토에서 넘어온 것: `preferred_username`을 사용자가 고칠 수 없게 하기. 진입 API와 승인 창구가 받는 토큰의 대상을 다르게 하기. 실행 도중 역할이 빠졌을 때 남은 도구 토큰. 원장 MCP 서버의 역할 둘에 맞춘 금고의 정책. `runtime`을 장악하면 어떤 역할의 도구 토큰이든 만들 수 있다는 남는 위험. `contracts/policy/input.schema.json`의 `decide`에서 `amount`의 설명. `m3.md` 7절의 "M1과 M2의 기준" 표에 단계 2에서 바뀌는 AC-06과 AC-09. 도구 토큰의 키를 다시 만들 때의 절차와 키의 이름(`docs/prd/m2-retro.md` 6절이 미룬 것).
- **T-105~T-111의 작업 파일이 굳힌 계약과 맞는지 본다.** 경로나 순서가 달라져야 하면 `docs/backlog/inbox/`에 제안하고 조정자에게 알린다. 단계 2의 새 필수 변수(`IDENTITY_MODE`, 금고의 주소와 토큰 파일)를 누가 언제 구성에 넣는지도 본다. T-105~T-107은 `infra/`를 갖지 않고 `make e2e`를 통과시켜야 하므로, 변수가 없을 때 뜨지 않는 서비스는 그 PR에서 구성이 깨진다. 구현에 새 의존성이 필요하면 무엇인지 같은 제안에 적는다(의존성을 넣는 작업은 T-105~T-107 앞에 따로 선다).

## 완료 기준

- AC-M3-23~31마다 채우는 모듈과 따르는 계약이 `m3.md` 7절에 있다.
- 확인한 것과 확인하지 못한 것이 `m3.md` 10절에 있다. 임시 코드는 저장소에 넣지 않는다. 남길 것은 `docs/spikes/`에 둔다.
- `make check`가 통과한다. `architect`(작성자와 다른 서브에이전트), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 사람 결정

- ADR-T083-08의 5번(운영자가 재개한 실행은 소유자의 이름으로, 역할 없이 나간다)은 인증과 권한의 원칙에 닿는다. **확정하기 전에 스레드에서 사람에게 묻는다.** 질문 하나에 결정 하나, 선택지와 권장안을 함께 낸다. 답을 기다리는 동안 다른 계약은 계속 쓴다.

## 참고

- 권하는 모델: Fable.
- 클라우드 세션에서 Docker로 두 이미지를 띄우는 법은 `docs/spikes/control-check.md`에 있다.
- 저장소는 공개다. 합성 사용자의 비밀번호, 클라이언트 비밀, 금고의 토큰을 문서와 예에 적지 않는다.
- T-092가 알린 것: 승인 창구가 요청한 사람을 얻는 자리는 `services/approvals/src/aiagenthub_approvals/identity.py` 하나이고, 명령 쪽은 `cli.py`의 `identity_headers`다. 단계 1은 `Authorization` 헤더가 있는 요청을 모두 401 `missing_identity`로 거부한다(`contracts/approvals/openapi.yaml`). 단계 2의 계약은 이 줄과 `invalid_token`의 쓰임을 함께 정한다.
- T-092의 보안 검토가 남긴 것(PR 102): 승인 창구는 `Host` 헤더를 보지 않는다(DNS 리바인딩). 단계 1에서는 루프백에만 열고 신원이 요청에 적힌 이름이라 받아들인 위험 안에 있다. 단계 2에서는 토큰이 막는다. 단계 2의 계약이 승인 창구가 받는 `Host`를 정할지, 토큰에 맡길지를 적는다.
- T-093의 설계 검토가 남긴 것(PR 105): 실행 서비스의 503 `ledger_unavailable`은 "이 요청으로 바뀐 것이 없다"는 보장이다(`contracts/approvals/writer.openapi.yaml`). 단계 2에서 금고의 자격증명을 받지 못했을 때의 답(`credentials_unavailable`)을 정할 때, 그것이 같은 보장을 갖는지와 승인 창구가 알아보는 코드(`ledger.py`의 `_REFUSALS`)에 넣을지를 함께 정한다. 지금대로면 승인 창구는 모르는 코드를 `execution_unknown`으로 읽는다.
- PR 107의 설계 검토가 남긴 것: `contracts/pending/`을 다시 만들면 `docs/03-workflow.md`의 "계약 먼저"대로 `contracts/pending/README.md`도 생긴다. T-106의 `owns`는 `contracts/pending/gateway/`뿐이라 그 README가 빠지는데 T-106은 `pending/`을 지우게 되어 있다. T-106의 작업 파일을 맞춰 볼 때 `owns`를 함께 맞춘다.

## 결과

**한 일.** Keycloak 26.8.4, OpenBao 2.7.4, PostgreSQL 18.7, agentgateway 1.8.1을 손으로 띄워 ADR-T083-08의 방향을 돌려 보고(`docs/spikes/stage-two-check.md`) 계약으로 굳혔다.

- 새 계약: `contracts/identity/`(로그인 토큰, `IDENTITY_MODE`, 세션의 소유자, Keycloak이 지킬 것), `contracts/vault/`(`LEDGER_CREDENTIALS_SOURCE`, 읽는 때, `credentials_unavailable`, 금고가 지킬 것), `contracts/pending/`(게이트웨이의 기준 설정과 실행 서비스의 명세의 바뀔 판, 옮기는 방법. 둘 다 구현 쪽과 검사가 견주는 파일이라 제자리에서 먼저 바꾸지 못한다).
- 고친 계약: 도구 토큰의 선택 클레임(`gateway/token.schema.json`), `gateway/README.md`의 "역할과 부서를 싣는 길"과 뒤의 세 절, `api/openapi.yaml`, `approvals/`의 넷, `tools/README.md`, `policy/`의 둘, `common.md`의 "단계 2에서 더하는 것"(변수, 네트워크, 오류 코드, 시간 제한, 로깅).
- 결정: ADR-T104-01(로그인 토큰과 세션의 소유자), ADR-T104-02(금고), ADR-T104-03(도구 토큰의 수명, 세션과 사용자의 묶음, 키 교체), ADR-0017(운영자의 재개. 사람 결정). ADR-T083-08은 대체됨으로 바꿨다.
- `docs/architecture/m3.md`: ADR 표, 6절의 단계 2 위험, 7절(AC-M3-23~31의 모듈과 계약, AC-06과 AC-09와 AC-15의 단계 2), 9절의 순서, 10절.

**방향에서 달라진 것 하나.** ADR-T083-08의 8번은 "시작할 때" 금고를 읽는다고 했다. 계약은 뜰 때 읽지 않고 새 접속을 맺을 때 읽는다(ADR-T104-02). 금고가 내려가 있어도 서비스는 뜨고 요청이 `credentials_unavailable`로 끝난다.

**참고에 온 것의 처리.**

- 단계 1의 `Authorization` 거부와 `invalid_token`: `header`에서는 지금 그대로(401 `missing_identity`), `oidc`에서는 `X-User-Id`를 읽지 않고 401 `invalid_token`이다. 한 프로세스가 두 방식을 함께 받지 않는다.
- 승인 창구의 `Host`: 보지 않는다. 토큰에 맡긴다(ADR-T104-01의 10번).
- `credentials_unavailable`: `ledger_unavailable`과 같은 보장(바뀐 것이 없다)이고 승인 창구가 알아보는 코드에 넣는다. 구현은 T-106(`_REFUSALS`)과 T-107이다.
- `contracts/pending/README.md`와 T-106의 `owns`: `pending/`의 파일 둘은 T-106과 T-107이 하나씩 옮기고, 남은 README와 `contracts/README.md`의 문장은 T-108이 정리하게 나눴다. 세 작업의 `owns`가 겹치지 않는다.
- `inbox/T-091-token-lifetime-and-session-owner.md`: 여기서 정했다(ADR-T104-03). 있던 가정을 글과 확인으로 옮기는 것이고 원칙을 바꾸지 않아 사람에게 올리지 않았다. 파일은 지웠다.
- PR 108의 검토가 남긴 옛 글 여섯을 고쳤다. `m3.md` 10절의 Docker 구성 줄, `common.md`의 "세 서비스 모두"와 DB 준비의 `expense-ledger-writer`, ADR-T087-01의 네트워크, `.env.example`과 `common.md`의 `AGENT_HUMAN_TEXT_TOOLS` 설명, `infra/README.md`의 `approvals-port` 줄.

**경로 밖을 고친 것.** `.env.example`의 주석 한 곳, `infra/README.md`의 한 문장, `docs/backlog/inbox/`의 파일 셋(T-091의 제안을 지우고, `docs/03-workflow.md`에 대한 제안과 신원의 방식의 짝을 실행 때 확인하자는 제안을 더함), `docs/backlog/`의 작업 파일(T-105~T-111을 고치고 T-115, T-116을 만듦). 조정자가 이 작업에 함께 맡긴 것이다.

**T-105~T-111과 맞춰 본 것.** 조정자의 요청으로 제안으로 두지 않고 이 PR에서 백로그에 바로 반영했다.

- 새 작업 둘. T-115(방식을 고르는 두 변수를 지금의 구성에 먼저 넣기, 의존성 선언 둘. T-105~T-107 앞)와 T-116(금고가 DB에 붙는 역할 `ledger_rotator`. T-108 앞).
- T-105, T-106, T-107의 `depends_on`에 T-115를, T-108의 `depends_on`에 T-115와 T-116을 더했다.
- T-106의 `owns`에서 `contracts/pending/gateway/`는 그대로다. T-107의 `owns`에 `contracts/approvals/writer.openapi.yaml`과 `contracts/pending/approvals/`를, T-108의 `owns`에 `contracts/pending/README.md`와 `contracts/README.md`를 더했다.
- T-107의 "시작할 때 읽는다"와 "서버가 뜨지 않거나"를 계약(뜰 때 읽지 않는다)에 맞췄고, 원장 MCP 서버가 선택 클레임이 든 도구 토큰을 받게 고치는 일을 넣었다(지금의 구현은 거부한다).
- T-105~T-111의 본문과 참고에 계약의 자리, 답의 코드, 더할 시험을 적었다.

**확인하지 못한 것.** `docs/spikes/stage-two-check.md`의 끝에 있다. 서비스의 코드가 없어 계약대로 도는지는 보지 못했다. 기준 설정 전체에 두 줄을 넣어 진짜 검사 서비스와 띄우지 않았다(시험 설정의 사본과 가짜 검사 서비스로 보았다). 연결 풀이 접속마다 새 비밀번호를 받게 하는 방법, 화면 로그인, Keycloak의 서명 키 교체, `quay.io`에서 이미지가 받아지는지도 보지 않았다.

**사람 결정.** ADR-0017(운영자가 재개한 실행이 전용 신청까지 이어 주는가)을 스레드에서 카드로 물었다. 프로젝트 소유자가 "조회만 이어 주기"(권장안)를 골랐다(2026-12-31). 권장안으로 먼저 써 둔 계약 그대로이고 ADR은 확정이다.
