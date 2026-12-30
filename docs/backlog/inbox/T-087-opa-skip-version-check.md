# OPA를 띄우는 구성에 --skip-version-check와 경로 셋을 넣는다

- 제안한 작업: T-087
- 필요한 역할: platform-dev(구성. T-094가 `opa` 컨테이너를 넣는다), architect(다른 계약의 예)
- 고칠 경로: infra/, contracts/gateway/README.md, contracts/approvals/approval-record.schema.json

## 무엇이 왜 필요한가

OPA 1.23.3의 `opa run`은 뜰 때 GitHub의 릴리스에 새 판이 있는지 묻는다. `opa run --help`에 `--skip-version-check`("disables version check against GitHub releases")가 있고 기본값은 묻는 쪽이다(2026-12-30에 받은 실행 파일로 확인). 모델 엔드포인트 말고는 바깥을 부르지 않는다는 규칙(`CLAUDE.md`의 "보안")에 걸린다. 그리고 OPA에 `packages/policy/` 전체를 넘기면 모든 판정이 판 없는 기본값이 된다. 넘길 것은 `transfer.rego`, `authz.rego`, `data` 셋이다.

계약(`contracts/policy/README.md`의 "OPA를 띄우는 방법")은 T-087이 고쳤다. 남은 것은 `opa` 컨테이너를 넣는 구성이 그 명령대로 띄우는 것이다. T-094의 "참고"에도 적었다.

## 이것이 없으면

막히는 작업은 없다. 경로를 잘못 넘긴 구성에서는 전용 신청이 모두 `policy_invalid`로 거부된다. OPA를 `internal`이 아닌 네트워크에 붙이는 구성에서는 뜰 때마다 GitHub로 요청이 나간다.

## 함께 볼 것

- `contracts/gateway/README.md`의 판정 기록 예와 `contracts/approvals/approval-record.schema.json`의 예에 든 `data_version`(`303d21cf…`)은 진짜 자료의 판(`b17ab522…`. `contracts/policy/result.schema.json`의 예)과 다르다. 형식의 예라 검사는 통과한다. T-094와 T-092의 "참고"에 적었다.
- `scripts/check_policy.py`가 예의 `data_version`을 자료의 판과 견주는 곳은 `contracts/policy/`뿐이다. 위의 두 파일은 맞춘 뒤 다시 어긋나도 검사가 잡지 못한다. 잡게 하려면 그 검사가 보는 디렉터리를 넓힌다.
