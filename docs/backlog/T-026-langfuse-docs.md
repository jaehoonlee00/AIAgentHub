---
id: T-026
title: Langfuse를 띄워 확인한 것을 설계 문서에 적기
role: architect
status: done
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

**한 일**

- 세 문서의 "띄워 보지 않았다"를 T-008의 결과로 바꿨다. SeaweedFS의 집계 전송과 조회 API의 주소도 적었다.
- 조정자의 요청으로 T-016의 제안(`inbox/T-016-trace-data-boundary.md`)도 함께 처리했다. `docs/architecture/m1.md` 7절에 트레이스 내용을 가리지 않는 것, 보내는 주소를 막지 않는 것, 내부 구간이 평문인 것을 적었다. 검토에서 나온 열람 권한과 보관 기간도 더했다.
- 처리한 inbox 파일 둘을 지웠다.

**검증**

- 병합된 T-008과 T-016의 결과, `infra/langfuse/`, 하네스의 설정 코드와 견줬다. Langfuse를 다시 띄우지는 않았다.
- `make check`가 통과한다.

**확인하지 못한 것**

- 하네스가 보낸 트레이스가 Langfuse에서 보이는 모습. T-021이 확인한다. T-008의 시험 스팬은 메시지를 계약의 `parts`가 아니라 `content`로 적었으므로, `parts` 형식의 표시도 아직 모른다.

**새로 생긴 일**

- `docs/backlog/inbox/T-026-verify-message-format.md`
