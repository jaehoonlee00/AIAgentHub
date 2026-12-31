# 구현과 함께 옮길 계약

여기의 파일은 M3 단계 2에서 **정한 내용**이다. 아직 제자리에 있지 않을 뿐이다. 그 계약을 구현하는 서비스는 구현 PR에서 이 파일을 제자리로 옮긴다. 상대편을 흉내 내는 시험은 옮겨지기 전에도 여기의 파일을 따른다. 설계는 `docs/architecture/m3.md`, 이렇게 두는 이유는 `docs/decisions/ADR-T034-05-pending-contracts.md`에 있다.

계약은 구현보다 먼저 병합하는 것이 규칙이다(`contracts/README.md`). 그런데 아래 둘은 구현 쪽의 설정이나 코드를 검사가 견주므로, 계약만 먼저 고치면 `make check`가 실패한다. 그래서 정한 내용을 여기에 두고, 구현하는 PR이 계약과 구현을 한 번에 바꾼다.

| 여기의 파일 | 옮길 자리 | 함께 바꿀 것 | 견주는 검사 |
|---|---|---|---|
| `gateway/reference-config.yaml` | `contracts/gateway/reference-config.yaml` | `services/gateway/`의 두 설정, 설정 검사의 새 항목 둘, 검사 서비스(두 값의 형식을 보고 정책의 물음에 넣기) | `services/gateway/check_config.py` |
| `approvals/writer.openapi.yaml` | `contracts/approvals/writer.openapi.yaml` | 실행 서비스(503 `credentials_unavailable`과 금고에서 읽기. `contracts/vault/README.md`) | `services/mcp-servers/expense-ledger/tests/test_writer_units.py`(`test_error_codes_match_the_contract`. 코드의 목록이 구현과 같아야 한다) |

## 옮기는 방법

- 기준 설정은 T-106이, 실행 서비스의 명세는 T-107이 옮긴다. 파일을 통째로 옮긴다. 옮기면서 내용을 바꾸지 않는다. 바꿔야 하면 그 PR에서 `architect` 검토를 받고 이유를 PR 설명에 적는다.
- 옮긴 파일은 여기서 지우고 위 표에서 그 줄을 뺀다. 제자리의 글이 이 디렉터리를 가리키는 문장도 함께 고친다(기준 설정은 `contracts/gateway/README.md`의 "역할과 부서를 싣는 길" 첫 문단, 실행 서비스의 명세는 제자리 파일의 설명에 있던 한 줄. 옮기면 그 줄은 사라진다). **둘 가운데 뒤에 옮기는 PR이 이 디렉터리를 이 글까지 통째로 지우고**, `contracts/README.md`의 "규칙"에 있는 `pending/`의 문장을 "지금은 없다"로 되돌린다. 두 작업은 함께 돌 수 있다. 뒤에 병합되는 쪽이 `main`을 받아 맞출 때 남은 파일이 없으면 지운다.
- 인증, 권한, 도구 경계, 비밀에 닿는다. 옮기는 PR은 `architect`와 `security-reviewer` 검토를 받는다(`docs/03-workflow.md`의 "계약 먼저").
- 제자리의 글(`contracts/gateway/README.md`의 "역할과 부서를 싣는 길")에는 단계 2의 약속이 이미 적혀 있다. 옮기는 PR은 그 글을 고치지 않아도 된다. 구현하다 글과 다르게 해야 하면 `architect` 검토를 받는다.

## 순서

- 이 파일이 옮겨지기 전에 진입 API가 도구 토큰에 `roles`와 `owns`를 실어도(T-105) 틀리는 것은 없다. 게이트웨이가 넘기지 않으므로 검사 서비스는 받지 못하고, 정책의 자료가 `token`이면 모든 신청이 `not_requester`로 닫힌다. 단계 1의 구성은 `header`라 싣지 않는다.
- 원장 MCP 서버가 두 클레임이 든 토큰을 받게 되는 것(T-107)이 진입 API가 싣는 것보다 늦으면, `oidc`로 띄운 구성에서 접수와 상태 읽기가 `isError`가 된다. 지금의 서버는 계약에 없는 클레임이 든 토큰을 받지 않는다. 그런 구성은 T-108이 처음 만들고 T-108은 셋 뒤다.

## 확인한 것

- 기준 설정이 지금의 파일과 다른 곳은 검사 서비스에 넘기는 `roles`, `owns` 두 줄과 그 주석뿐이다.
- 실행 서비스의 명세가 지금의 파일과 다른 곳은 설명의 한 줄(`credentials_unavailable`의 보장)과 코드 목록의 한 값이다. 제자리의 파일에 있는 "구현과 함께 들어온다"는 한 줄은 여기의 파일에 없다.
- 같은 두 줄을 시험 설정의 사본에 넣어 agentgateway 1.8.1에 띄워 보았다(`docs/spikes/stage-two-check.md`). 클레임이 있으면 형까지 그대로 가고, 없으면 키가 빠진 채로 가며 호출은 막히지 않는다. 기준 설정의 파일 그대로를 띄워 보지는 않았다.
