"""`.env.example`이 계약과 Compose 구성의 변수를 빠뜨리지 않는지 확인한다."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEXT = (ROOT / ".env.example").read_text(encoding="utf-8")
SETTINGS = dict(re.findall(r"^([A-Z][A-Z0-9_]*)=(.*)$", TEXT, re.M))
COMMENTED = dict(re.findall(r"^# ([A-Z][A-Z0-9_]*)=(.*)$", TEXT, re.M))


def test_settings_have_no_values() -> None:
    assert {"MODEL_BASE_URL", "MODEL_NAME", "MODEL_API_KEY"} <= SETTINGS.keys()
    assert not any(SETTINGS.values())


def test_every_variable_in_the_contract_is_listed() -> None:
    contract = (ROOT / "contracts/common.md").read_text(encoding="utf-8")
    # 변수의 표는 마일스톤마다 하나씩 있다. 첫 표만 읽으면 뒤에 더한 변수의 빠짐을 놓친다.
    tables = [part.split("\n\n")[0] for part in contract.split("| 변수 | 쓰는 곳 |")[1:]]
    assert len(tables) == 4
    names = {
        name
        for table in tables
        for row in table.splitlines()[2:]
        for name in re.findall(r"`(\w+)`", row.split("|")[1])
    }
    assert {"CONTEXT_PACKAGES_DIR", "CONTRACT_LOOKUP_URL", "LEDGER_WRITER_DB_PASSWORD"} <= names
    assert {"IDENTITY_MODE", "LEDGER_CREDENTIALS_SOURCE"} <= names
    assert {"OIDC_ISSUER", "VAULT_TOKEN_FILE", "LEDGER_ROTATOR_DB_PASSWORD"} <= names
    assert {"CONSOLE_ORIGIN", "TRAIL_AUDIT_LOG_PATH"} <= names
    assert len(names) > 20
    assert names <= SETTINGS.keys() | COMMENTED.keys()


def test_every_variable_compose_reads_is_listed() -> None:
    files = ("infra/compose.yaml", "infra/compose.stage2.yaml")
    compose = "".join((ROOT / file).read_text(encoding="utf-8") for file in files)
    pinned = (ROOT / "scripts/agentgateway.env").read_text(encoding="utf-8")
    # 사람이 바꾸는 값이 아니다. 버전과 해시는 고정돼 있고 LOCAL_DIR는 compose.sh가 준다.
    internal = {*re.findall(r"^(\w+)=", pinned, re.M), "LOCAL_DIR"}
    names = set(re.findall(r"(?<!\$)\$\{(\w+)", compose))
    assert names - internal == names & SETTINGS.keys()
