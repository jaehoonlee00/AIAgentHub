---
id: T-141
title: 콘솔을 구성에 넣기
role: platform-dev
status: todo
phase: 4
milestone: M4
depends_on: [T-132, T-135, T-136]
owns: [infra/, .env.example, Makefile, contracts/common.md, contracts/console/README.md, scripts/tests/test_env_example.py, evals/e2e/conftest.py, evals/e2e/failure_boundary/, evals/e2e/vault/, contracts/approvals/README.md, docs/decisions/ADR-T128-03-trail-served-by-approval-desk.md]
---

## 목표

`make up-stage2` 하나로 콘솔까지 떠서, 브라우저로 `http://localhost:8020`을 열어 로그인하고 물을 수 있게 한다. 콘솔을 붙인 뒤에도 에이전트 쪽에서 승인으로 가는 길이 없어야 한다. 그림은 `docs/architecture/m4.md` 1절이다.

## 산출물

- `infra/images/console.Dockerfile`: Node는 빌드 단계에만. 도는 이미지는 파이썬이고 화면의 파일과 실려 나가는 꾸러미의 고지문이 든다. npm 저장소의 주소는 `NPM_REGISTRY_URL`로 바꾼다. 클라우드 세션의 인증서로도 만들어진다.
- 단계 2의 구성에 `console`, `api-hop`과 네트워크 다섯. 콘솔만 `localhost:8020`으로 연다. 종단 시험의 구성에도 넣고, 포트를 바꾸면 영역의 돌아올 주소가 함께 바뀐다(T-132).
- 감사 기록을 읽는 그룹과 `750`, 승인 창구에 읽기 전용 볼륨 둘과 변수 둘. **이미 있는 볼륨을 옮기는 절차**를 `infra/README.md`에 둔다.
- **읽는 그룹의 번호를 다른 것으로 바꾼다.** 계약과 ADR-T128-03에 적힌 `10003`은 OPA 이미지의 사용자와 그룹의 번호다(`infra/images/opa.Dockerfile`). OPA에 그 볼륨이 붙지 않아 열리는 길은 없지만, "다른 컨테이너에는 그룹도 주지 않는다"와 어긋난다. 쓰지 않는 번호를 골라 계약과 ADR도 이 PR에서 고친다.
- `contracts/console/README.md`의 변수 표를 `contracts/common.md`로 옮긴다. 구성 시험이 그 표를 읽는다. 같은 파일의 "M4에서 더하는 것"에서 "아직 구현되지 않았다"를 지운다.
- `infra/tools/up.sh`: 콘솔을 띄우고, **`--stage2`가 단계 1의 프로젝트 이름을 거절한다**(`docs/prd/m3-retro.md` 6절).
- `infra/README.md`: 콘솔을 여는 법. 다른 서비스의 주소는 `127.0.0.1`로만 적는다(ADR-T128-02).
- AC-16의 시험과 `evals/e2e/vault/`의 로그를 모으는 시험이 새 컨테이너 둘의 환경과 로그도 본다.

## 완료 기준

- 구성 시험이 새 네트워크 다섯의 구성원을 `m4.md` 1절의 표와 견준다. `runtime`의 컨테이너에서 콘솔의 주소마다 연결을 시도해 닿지 않는다. 콘솔과 `api-hop`의 환경에 비밀이 없다.
- 띄운 구성에서 코드로 로그인해 콘솔을 거쳐 질문과 승인이 한 번씩 되고, 처리 기록에서 진짜 게이트웨이가 쓴 감사 기록이 `found`다.
- 그룹이 없는 컨테이너는 감사 기록을 읽지 못하고, 승인 창구는 읽되 쓰지 못한다. 옛 권한의 볼륨에서 옮기는 절차를 따라 해 보았다.
- 콘솔이 내려가도 나머지는 그대로 돌고, 단계 1의 구성(`make up`)은 바뀌지 않았다.
- `make check`, `make check-integration`, `make e2e`가 통과한다. 구성을 바꾸므로 `E2E_STAGE=2 make e2e`도 한 번 돌린다(CI는 돌리지 않는다). `security-reviewer`, `architect`(`contracts/`), `code-reviewer` 검토를 받았다.

## 참고

- 채우는 기준: AC-M4-08, 13, 21, 22, 24.
- 화면이 다 되기를 기다리지 않는다. T-137 앞이면 뼈대의 빈 화면으로 이미지를 만든다. T-140 앞이면 실행 시각은 비어 있다.
- CI의 Docker Compose(5.1.3)는 세션의 것보다 낮아, 구성의 어떤 항목을 조용히 무시한다. 세션에서 통과하고 CI에서만 실패하면 먼저 의심한다.

## 결과

(끝낼 때 적는다)
