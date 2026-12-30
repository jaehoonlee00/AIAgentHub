# OPA를 띄우는 명령에 --skip-version-check를 넣는다

- 제안한 작업: T-087
- 필요한 역할: architect(계약), platform-dev(구성)
- 고칠 경로: contracts/policy/README.md, infra/

## 무엇이 왜 필요한가

OPA 1.23.3의 `opa run`은 뜰 때 GitHub의 릴리스에 새 판이 있는지 묻는다. `opa run --help`에 `--skip-version-check`("disables version check against GitHub releases")가 있고 기본값은 묻는 쪽이다(2026-12-30에 받은 실행 파일로 확인). 판정에는 영향이 없지만 모델 엔드포인트 말고는 바깥을 부르지 않는다는 규칙(`CLAUDE.md`의 "보안")에 걸린다. `contracts/policy/README.md`의 "OPA를 띄우는 방법"에 적힌 명령에는 이 옵션이 없다. 계약의 명령과 OPA를 띄우는 구성에 `--skip-version-check`를 넣는다.

OPA는 네트워크 `policy`(`internal`)에만 붙으므로 그 구성에서는 물음이 나가지 못하고 실패할 뿐이다. 그래도 명령에 적어 두면 네트워크를 달리 붙인 환경에서도 나가지 않는다.

`packages/policy/README.md`의 명령과 `packages/policy/integration/`의 시험은 이미 이 옵션을 넣어 띄운다.

## 이것이 없으면

막히는 작업은 없다. OPA를 `internal`이 아닌 네트워크에 붙이는 구성에서는 뜰 때마다 GitHub로 요청이 나간다.

## 함께 볼 것

- `contracts/gateway/README.md`의 판정 기록 예와 `contracts/approvals/approval-record.schema.json`의 예에 든 `data_version`(`303d21cf…`)은 진짜 자료의 판(`b17ab522…`. `contracts/policy/result.schema.json`의 예)과 다르다. 형식의 예라 검사는 통과하지만, 고칠 때 함께 맞추면 읽는 사람이 헷갈리지 않는다.
