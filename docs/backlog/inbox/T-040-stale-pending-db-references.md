# `app.context_packages`가 아직 pending에 있다고 적은 문서 고치기

- 제안한 작업: T-040
- 필요한 역할: architect
- 고칠 경로: contracts/context/README.md, docs/architecture/m2.md, contracts/common.md, infra/

## 무엇이 왜 필요한가

T-040이 `contracts/pending/db/app-context-packages.sql`을 `contracts/db/app.sql`의 끝으로 옮기고 지웠다. `contracts/context/README.md`의 "판을 남기고 되찾기" 마지막 줄("표는 아직 … 있다")과 `docs/architecture/m2.md` 5절의 "정의는 `contracts/pending/db/app-context-packages.sql`이다"가 없는 파일을 가리킨다. 되찾는 명령의 이름(`python -m aiagenthub_db.context_package <판>`)과 끝나는 코드는 `contracts/db/README.md`의 "읽은 컨텍스트 패키지의 판"에 적었으니 두 문서가 그곳을 가리키면 된다. `contracts/common.md`의 환경 변수 표에는 이 명령이 `DATABASE_URL`을 읽는다는 것이 없다. `m2.md`의 "확인하지 못한 것"에 있는 "`app.context_packages`의 SQL은 돌려 보지 않았다"도 옛말이다. T-040이 PostgreSQL 18.7에서 돌렸다.

명령을 어디서 돌리는지도 정해야 한다(PR 47의 `architect` 검토). `aiagenthub_db`는 `migrate` 이미지에만 있고 그 컨테이너는 `DATABASE_ADMIN_URL`만 받는다. `DATABASE_URL`은 `runtime` 컨테이너에만 있다. 지금 되는 길은 호스트에서 `runtime` 역할의 주소를 만들어 주는 것뿐이다. `infra/`도 닿는다.

`contracts/pending/README.md`의 표와 "확인한 것"의 줄은 T-045가 정리하기로 돼 있어 여기에 넣지 않는다.

## 이것이 없으면

막히는 작업은 없다. T-043(하네스)이 표의 정의를 찾을 때 없는 경로를 보게 된다. 판으로 되찾은 내용을 읽는 종단 시험(T-047, T-050)은 명령을 돌릴 자리를 스스로 정해야 한다.
