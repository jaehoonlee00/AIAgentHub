---
id: T-116
title: 금고가 DB에 붙는 역할 ledger_rotator
role: db-dev
status: done
phase: 4
milestone: M3
depends_on: [T-103, T-104]
owns: [db/, contracts/db/README.md]
---

## 목표

단계 2에서 금고(OpenBao)는 원장의 세 접속 역할의 비밀번호를 바꾼다. 그 일을 관리 역할이 아니라 그것만 할 수 있는 역할로 하게 한다. 계약은 `contracts/vault/README.md`의 "금고를 준비하는 쪽이 지킬 것"과 `contracts/common.md`의 "단계 2에서 더하는 것"(변수 `LEDGER_ROTATOR_DB_PASSWORD`)이고, 이유는 ADR-T104-02다.

## 산출물

- `python -m aiagenthub_db`가 `LEDGER_ROTATOR_DB_PASSWORD`가 있을 때만 `ledger_rotator`를 만든다. `LOGIN`, `CREATEROLE`, 그 밖의 속성은 끈다. 세 접속 역할(`ledger_reader`, `ledger_intake`, `ledger_writer`)을 `WITH ADMIN TRUE, INHERIT FALSE, SET FALSE`로 준다. 표와 스키마의 권한은 주지 않는다.
- 돌 때마다 변수의 값으로 `ledger_rotator`의 비밀번호를 다시 정한다. 금고를 새로 띄운 뒤 준비를 다시 하는 길이다.
- 변수가 없으면 역할을 만들지 않고, 지금과 같은 결과다. 단계 1의 구성과 시험이 그대로 돈다. 앞서 만든 역할이 남아 있는데 변수가 없을 때 어떻게 할지(그대로 두기, 로그인 끄기) 정해 `contracts/db/README.md`에 적는다.
- 비밀번호가 다른 다섯 역할의 것과 같으면 지금의 규칙대로 DB에 접속하지 않고 `config.invalid`로 끝난다.
- `contracts/db/README.md`의 접속 역할 표에 한 줄.

## 완료 기준

- 통합 시험(PostgreSQL 18): `ledger_rotator`로 세 역할의 비밀번호를 바꿀 수 있다. 관리 역할의 비밀번호 바꾸기, `SET ROLE ledger_writer`, 슈퍼유저 주기, 원장과 앱의 표 읽기가 거절된다. 변수 없이 돌리면 역할이 생기지 않는다. 두 번 돌려도 결과가 같다.
- 비밀번호가 로그와 오류의 글에 남지 않는다.
- `make check`, `make check-integration`이 통과한다. `architect`(`contracts/db/`), `security-reviewer`, `code-reviewer` 검토를 받았다.

## 참고

- 권하는 모델: Opus 5.6, 노력 중간.
- T-104가 PostgreSQL 18.7에서 손으로 보았다(`docs/spikes/stage-two-check.md`). `CREATEROLE`이라 새 로그인 역할은 만들 수 있다. 받아들인 위험이다(ADR-T104-02).
- `infra/`와 `contracts/common.md`를 고치지 않는다. 변수의 줄은 T-104가 계약에 적어 두었고, 단계 2의 구성이 변수를 넘기는 것은 T-108이다. 그래서 T-115와 함께 돌 수 있다.
- `migrate`가 돌 때마다 세 접속 역할의 비밀번호를 변수의 값으로 정하는 지금의 동작은 바꾸지 않는다. 그 뒤에 금고의 준비를 다시 하는 것은 띄우는 명령의 일이다(T-108).
- T-105~T-107과 함께 돈다. 경로가 겹치지 않는다.

## 결과

**한 일.**

- `python -m aiagenthub_db`가 `LEDGER_ROTATOR_DB_PASSWORD`가 있을 때만 `ledger_rotator`를 만든다. `LOGIN`과 `CREATEROLE`만 켜고, 세 접속 역할을 `WITH ADMIN TRUE, INHERIT FALSE, SET FALSE`로 준다. 돌 때마다 비밀번호, 속성, 소속을 되돌리고(접속 역할의 만료, 접속 수, 설정도), 손으로 준 표와 스키마의 권한과 이 역할이 남에게 준 소속을 거둔다.
- **변수가 없는데 역할이 남아 있으면 지우지 않고 닫는다.** 로그인과 `CREATEROLE`을 끄고, 비밀번호를 지우고, 소속을 거둔다. 까닭은 `contracts/db/README.md`의 "금고가 DB에 붙는 역할"에 적었다.
- `contracts/db/README.md`에 접속 역할 표의 한 줄과 위 절을 더했다.

**검증.** PostgreSQL 18.7에서 시험했다(`db/tests/test_rotator.py`).

- 세 역할과 자기의 비밀번호를 바꾼다. 관리 역할과 `runtime`의 비밀번호, `SET ROLE`, 슈퍼유저 주기, `app`과 `ledger`의 표 읽기는 거절된다.
- 변수가 없거나 비어 있으면 역할이 없다. 두 번 돌려도 같다. 닫은 뒤 다시 열린다. 닫으면 열려 있던 접속도 비밀번호를 바꾸지 못한다(닫기 전에 접속 역할로 바꿔 탄 접속은 예외다).
- 앞의 다섯 비밀번호와 하나씩 같게 주면 `config.invalid`다. 비밀번호가 표준 출력, 표준 오류, 서버에 보내는 문장에 없다.
- `make check-integration`: 첫 커밋에서 583개 통과. 그 뒤 `db/tests`는 47개 통과. `make check`: 2827개 통과, 2개 건너뜀.

**확인하지 않은 것.** 이 명령이 만든 역할에 진짜 OpenBao를 붙여 보지 않았다. 같은 속성의 역할로 T-104가 확인했고, 구성에서 붙이는 것은 T-108이다.

**검토에서 드러난 것.** `ledger_rotator`를 쥔 쪽은 접속 역할의 이름을 바꿔 두거나 미리 바꿔 탄 접속을 열어 둘 수 있고, `migrate`를 다시 돌려도 닫아도 되돌아가지 않는다. 막지 않고 계약에 적었다. 정상인 금고에서는 생기지 않고, 장악되면 원장의 세 역할이 장악된 것이라는 위험은 이미 받아들였다.

**새로 생긴 일.** `docs/backlog/inbox/T-116-vault-must-hash-passwords.md`(T-108 전에 볼 것).

**T-108이 알 것.** 단계 2의 구성에서 변수를 빼고 `migrate`를 돌리면 역할이 닫혀 금고가 비밀번호를 바꾸지 못한다. `ADMIN` 옵션이 있는 역할은 자기에게 `SET`을 켠 소속을 줄 수 있다. ADR-T104-02가 받아들인 위험 안의 일이고, `migrate`를 다시 돌리면 거둬진다.
