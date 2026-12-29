---
id: T-052
title: 클라우드 실행 도구의 검토 제안 반영
role: platform-dev
status: todo
phase: 4
milestone: M2
depends_on: [T-045]
owns: [infra/tools/, infra/tests/test_cloud.py, infra/tests/test_model_relay.py, infra/README.md]
---

## 목표

T-030의 재검토(PR 43의 `code-reviewer`, `security-reviewer` 재검토 댓글)가 남긴 막지 않는 제안 여덟을 반영한다. M2의 실모델 평가(T-054)가 이 도구로 돈다. 급하지 않아서 `infra/`를 쥔 T-045 뒤에 둔다.

## 산출물

- `cloud.sh`의 준비 확인을 `relay.log`의 "듣는 중" 줄을 기다리는 것으로 바꾼다.
- 허용 목적지를 통제 대상인 `runtime` 안에서 읽지 않게 한다. 호스트에서 `.Config.Env`로 읽거나 `--allow`를 `호스트:포트` 글자만 받게 한다.
- 게이트웨이 주소 대조가 `IPAM.Config`의 첫 항목만 보는 것(IPv6가 먼저 오는 환경).
- `docker inspect` 시간 초과 분기의 시험.
- `model_relay.py`가 요구하는 파이썬의 최소 버전을 적는다(f-string 식 안의 `\r\n`).
- README의 두 문장: "1초 안"(Docker가 느리면 최대 5초), "터널 안은 TLS라서"("보지 않는다"가 정확하다).
- `up`과 `down` 사이에 `CLOUD_RELAY_PORT`가 바뀌고 pid 파일을 잃은 경우는 고칠지 정하고 이유를 적는다.

## 완료 기준

- 제안 여덟마다 반영했는지, 하지 않았으면 왜인지 "결과"에 있다.
- `infra/tests/`의 시험과 `make check`가 통과한다. `infra/tools/cloud.sh up`으로 띄워 실제 모델에 질문 하나가 닿는다. T-030의 보안 검토가 돌려 본 표(다른 호스트, 다른 출발지는 거부)를 다시 돌려 같은 결과다.
- `security-reviewer`와 `code-reviewer` 검토를 받았다.

## 참고

- 막히는 작업은 없다. T-054는 이 작업을 기다리지 않는다. 둘이 같은 때 돌면 T-054는 병합된 `main`의 도구를 쓴다.
- T-045가 클라우드 구성에 `contract-check`를 넣은 뒤다. 그 구성과 맞는지 함께 본다.

## 결과

(끝낼 때 채운다)
