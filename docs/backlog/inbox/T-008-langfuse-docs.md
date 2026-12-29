# Langfuse를 띄워 확인한 것을 설계 문서에 반영

- 제안한 작업: T-008
- 필요한 역할: architect
- 고칠 경로: contracts/telemetry/README.md, docs/spikes/stack-check.md, docs/architecture/m1.md

## 무엇이 왜 필요한가

세 문서가 Langfuse를 아직 띄워 보지 않았다고 적는다. T-008에서 Valkey와 SeaweedFS로 띄웠고, 계약의 스팬을 보내 화면과 API에서 확인했다. SeaweedFS도 기본으로 집계 정보를 밖으로 보낸다는 점(`-master.telemetry=false`로 끔)과, 예전 조회 API가 404라 `/api/public/v2/observations`를 써야 한다는 점을 함께 적는다.

## 이것이 없으면

막히는 작업은 없다. 뒤의 작업이 이미 확인한 것을 다시 확인할 수 있다.
