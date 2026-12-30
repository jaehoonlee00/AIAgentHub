# M2 통합 검증에서 확인한 것을 설계와 계약의 글에 반영한다

- 제안한 작업: T-053
- 필요한 역할: architect
- 고칠 경로: docs/architecture/m2.md(10절), contracts/telemetry/README.md("Langfuse에서 찾기")

## 무엇이 왜 필요한가

두 문서가 하네스가 보낸 스팬의 `context_version` 키를 Langfuse에서 찾을 수 있는지를 아직 확인하지 못한 것으로 적는다. T-053이 화면과 API에서 확인했다(`docs/prd/m2-verification.md`의 "Langfuse에서 본 것"). 10절의 나머지도 대부분 다른 작업이 확인했고, 그 표가 같은 보고에 있다. 글을 결과로 바꾸거나 보고를 가리키게 한다. `contracts/`를 고치므로 `architect` 검토를 받는다.

## 이것이 없으면

막히는 작업은 없다. 이미 확인한 것을 다음 작업이 다시 확인할 수 있다.
