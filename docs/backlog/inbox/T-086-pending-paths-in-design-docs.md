# 옮긴 계약의 옛 경로를 가리키는 글

T-086(PR 100)이 `contracts/pending/db/ledger.sql`과 `contracts/pending/context/bindings.json`을 제자리로 옮겼다. 그 PR의 `architect` 검토가 옛 경로를 가리키는 채 남은 글을 찾았다. T-086의 `owns` 밖이라 고치지 않았다. 계약의 내용이 틀린 곳은 없고 가리키는 경로와 시제만 다르다.

- `docs/architecture/m3.md` 143, 184, 399줄: `pending/db/`, `contracts/pending/db/ledger.sql`을 `contracts/db/ledger.sql`로.
- `docs/decisions/ADR-T083-03-ledger-write-model-and-roles.md` 24줄: 같은 경로. "따를 것"의 "18에서의 확인은 마이그레이션을 넣는 작업의 시험이 한다"는 T-086에서 끝났다. 본문은 두고 한 줄을 덧붙인다.
- `contracts/approvals/writer.openapi.yaml` 9줄은 T-092의 작업 파일에 이미 고칠 일로 적혀 있다.

맡을 역할: `architect`. 글만 고친다.
