---
id: T-026
title: Langfuse를 띄워 확인한 것을 설계 문서에 적기
role: architect
status: todo
phase: 4
milestone: M1
depends_on: [T-008]
owns: [contracts/telemetry/README.md, docs/spikes/stack-check.md, docs/architecture/m1.md]
---

## 목표

세 문서는 Langfuse를 아직 띄워 보지 않았다고 적는다. T-008이 띄워 확인했으므로, 뒤의 작업이 같은 것을 다시 확인하지 않게 고친다.

## 산출물

- 세 문서에서 "띄워 보지 않았다"는 내용을 T-008의 결과로 바꾼다. Valkey와 SeaweedFS로 뜨고, 계약의 스팬을 세션 ID로 화면과 API에서 볼 수 있다.
- SeaweedFS도 기본으로 집계 정보를 밖으로 보낸다. `-master.telemetry=false`로 끈다.
- 예전 조회 API(`/api/public/traces`, `/api/public/sessions`)는 404다. `/api/public/v2/observations`를 쓴다.
- `docs/backlog/inbox/T-008-langfuse-docs.md`를 지운다. `owns` 밖이지만 이 작업이 지운다.

## 완료 기준

- 적은 내용이 T-008의 결과, `infra/langfuse/README.md`와 어긋나지 않는다. 확인하지 못한 것은 그렇게 적는다. T-008이 본 것은 시험 스팬이고 하네스가 보낸 트레이스가 아니다. 하네스의 트레이스는 T-021이 확인한다.
- `make check`가 통과한다.

## 참고

- 막는 작업은 없다. 위의 사실은 병합 전의 T-008 브랜치에서 옮겼다. 병합된 내용이 다르면 그쪽을 따른다.

## 결과

(끝낼 때 채운다)
