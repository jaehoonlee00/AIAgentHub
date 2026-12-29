# 틀린 내용이 판의 자리를 먼저 차지하는 것을 막을 자리 정하기

- 제안한 작업: T-040
- 필요한 역할: architect
- 고칠 경로: contracts/context/README.md, contracts/harness/README.md, contracts/db/, services/harness/, db/

## 무엇이 왜 필요한가

`app.context_packages`는 `content`의 해시가 `version`과 같은지 보지 않는다. `runtime`의 접속을 쥔 쪽이 아직 남지 않은 판에 틀린 내용을 먼저 넣으면, 하네스의 `INSERT ... ON CONFLICT (version) DO NOTHING`은 오류 없이 지나가 하네스가 그대로 뜨고, 그 판의 내용은 관리 역할이 손대기 전까지 되찾지 못한다. 되찾는 명령이 1로 끝날 때에야 드러난다(PR 47의 `security-reviewer` 검토, `contracts/db/README.md`의 "막지 않는 것"). 틀린 내용이 맞는 것처럼 나오지는 않는다.

막을 자리는 둘이다.

- 하네스가 넣은 뒤 그 판의 줄을 다시 읽어 자기 내용과 견주고, 다르면 뜨지 않는다. "넣지 못하면 시작하지 않는다"가 자리를 빼앗긴 경우에도 참이 된다. 계약 둘과 하네스를 고친다.
- 표에 `CHECK (version = encode(sha256(convert_to(content, 'UTF8')), 'hex'))`를 둔다. 자리 차지가 없어진다. 표의 정의를 바꾸는 일이라 새 마이그레이션이 필요하고, 되찾는 명령의 "해시가 다르다"를 보는 시험은 관리 역할로 제약을 떼고 넣어야 한다. PostgreSQL 18에서 이 CHECK가 받아들여지는지는 돌려 보지 않았다.

## 이것이 없으면

막히는 작업은 없다. M2에서는 막지 않는 것으로 계약에 적혀 있다. T-043이 하네스의 판 남기기를 만들기 전에 정하면 고칠 곳이 줄어든다.
