import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import jwt
import pytest
from aiagenthub_api.tokens import TokenSigner

SCRIPT = Path(__file__).resolve().parents[1] / "tools/make_secrets.py"
# 접속 역할의 비밀번호. 뒤의 둘은 M3에서 생겼다.
DB_ROLES = ("RUNTIME_DB", "LEDGER_READER_DB", "LEDGER_INTAKE_DB", "LEDGER_WRITER_DB")


def run(directory: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, SCRIPT, *options, directory], capture_output=True, text=True
    )


def read_settings(directory: Path) -> dict[str, str]:
    lines = (directory / "secrets.env").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if not line.startswith("#"))


@pytest.fixture
def made(tmp_path: Path) -> Path:
    directory = tmp_path / "local"
    result = run(directory)
    assert result.returncode == 0, result.stderr
    # 만든 값을 화면에 찍지 않는다.
    assert not any(
        value in result.stdout for value in read_settings(directory).values() if len(value) > 8
    )
    return directory


def test_token_signed_with_the_key_verifies_with_the_public_key(made: Path) -> None:
    key_id = read_settings(made)["TOOL_TOKEN_KEY_ID"]
    signer = TokenSigner((made / "keys/tool-token.pem").read_bytes(), key_id)
    token = signer.sign(subject="finance-01", agent_id="expense-agent", session_id="s", run_id="r")

    jwks = json.loads((made / "keys/jwks.json").read_text(encoding="utf-8"))
    assert [key.keys() & {"d"} for key in jwks["keys"]] == [set()]
    key = jwt.PyJWKSet.from_dict(jwks)[jwt.get_unverified_header(token)["kid"]]
    claims = jwt.decode(token, key, algorithms=["ES256"], audience="mcp-gateway")
    assert claims["sub"] == "finance-01"


def test_secrets_are_distinct_and_random(made: Path, tmp_path: Path) -> None:
    names = [f"{role}_PASSWORD" for role in ("POSTGRES", *DB_ROLES)] + ["SESSION_KEY"]
    other = tmp_path / "other"
    assert run(other).returncode == 0
    values = [read_settings(directory)[name] for directory in (made, other) for name in names]
    assert len(set(values)) == len(values)
    # agentgateway의 세션 키는 16진수 64자여야 한다.
    assert all(len(bytes.fromhex(value)) == 32 for value in values)


def test_secrets_made_before_m3_get_only_the_missing_passwords(made: Path) -> None:
    """예전에 만든 secrets.env에는 M3의 두 역할의 비밀번호가 없다. 있던 값은 그대로 둔다."""
    path = made / "secrets.env"
    before = read_settings(made)
    added = [f"{role}_PASSWORD" for role in DB_ROLES[2:]]
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    old = "".join(line for line in lines if line.split("=")[0] not in added)
    path.write_text(old.rstrip("\n"), encoding="utf-8")  # 끝의 줄 바꿈도 없다

    result = run(made)
    assert result.returncode == 0, result.stderr
    after = read_settings(made)
    assert list(after) == [name for name in before if name not in added] + added
    assert {name: after[name] for name in before if name not in added} == {
        name: value for name, value in before.items() if name not in added
    }
    assert all(len(bytes.fromhex(after[name])) == 32 for name in added)
    assert not {after[name] for name in added} & set(before.values())
    assert len({after[f"{role}_PASSWORD"] for role in ("POSTGRES", *DB_ROLES)}) == 5
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [name for name in added if name in result.stdout] == added
    assert not any(after[name] in result.stdout for name in added)
    # 다 있으면 다시 불러도 바뀌지 않는다.
    text = path.read_bytes()
    assert run(made).returncode == 0
    assert path.read_bytes() == text


def test_only_the_runtime_user_can_read_the_private_key(made: Path) -> None:
    key = (made / "keys/tool-token.pem").stat()
    assert stat.S_IMODE(key.st_mode) == 0o600
    assert key.st_uid == int(read_settings(made)["RUNTIME_UID"]) != 0
    assert stat.S_IMODE((made / "secrets.env").stat().st_mode) == 0o600
    assert (made / "secrets.env").stat().st_uid == os.getuid()
    assert stat.S_IMODE((made / "keys/jwks.json").stat().st_mode) == 0o644


def contents(directory: Path) -> dict[Path, bytes]:
    return {path: path.read_bytes() for path in directory.rglob("*") if path.is_file()}


def test_existing_files_are_kept(made: Path) -> None:
    before = contents(made)
    assert len(before) == 3
    assert run(made).returncode == 0
    assert contents(made) == before

    # 하나만 없으면 그것만 만든다. 공개 키는 남아 있는 개인 키에서 다시 나온다.
    (made / "keys/jwks.json").unlink()
    assert run(made).returncode == 0
    assert contents(made) == before


def test_key_owned_by_another_user_is_reported(made: Path) -> None:
    settings = made / "secrets.env"
    uid = read_settings(made)["RUNTIME_UID"]
    text = settings.read_text(encoding="utf-8")
    settings.write_text(text.replace(f"RUNTIME_UID={uid}", f"RUNTIME_UID={uid}9"), encoding="utf-8")
    result = run(made)
    assert result.returncode != 0
    assert "RUNTIME_UID" in result.stderr


def test_mismatched_keys_are_reported(made: Path) -> None:
    (made / "keys/tool-token.pem").unlink()
    result = run(made)
    assert result.returncode != 0
    assert "맞지 않는다" in result.stderr


def test_new_tool_key_changes_the_three_together(made: Path) -> None:
    before = contents(made)
    result = run(made, "--new-tool-key")
    assert result.returncode == 0, result.stderr
    settings = read_settings(made)
    assert settings["TOOL_TOKEN_KEY_ID"] == "k2"
    # 키와 이름만 바뀐다. DB 비밀번호와 SESSION_KEY는 그대로다.
    old = before[made / "secrets.env"].decode()
    text = (made / "secrets.env").read_text(encoding="utf-8")
    assert text == old.replace("TOOL_TOKEN_KEY_ID=k1", "TOOL_TOKEN_KEY_ID=k2")
    jwks = json.loads((made / "keys/jwks.json").read_text(encoding="utf-8"))
    # 유효한 키는 한 번에 하나다.
    assert [key["kid"] for key in jwks["keys"]] == ["k2"]
    assert (made / "keys/tool-token.pem").read_bytes() != before[made / "keys/tool-token.pem"]
    test_token_signed_with_the_key_verifies_with_the_public_key(made)
    test_only_the_runtime_user_can_read_the_private_key(made)
    assert "PRIVATE" not in result.stdout
    # 다음에 그냥 부르면 그대로다. 또 부르면 다음 이름이다.
    after = contents(made)
    assert run(made).returncode == 0 and contents(made) == after
    assert run(made, "--new-tool-key").returncode == 0
    assert read_settings(made)["TOOL_TOKEN_KEY_ID"] == "k3"


# --- 단계 2


@pytest.fixture
def stage2(tmp_path: Path) -> Path:
    directory = tmp_path / "stage2"
    result = run(directory, "--stage2")
    assert result.returncode == 0, result.stderr
    for value in known(directory):
        assert value not in result.stdout + result.stderr
    return directory


def known(directory: Path) -> list[str]:
    """단계 2에서 더 만든 비밀."""
    passwords = json.loads((directory / "keycloak/user-passwords.json").read_bytes())
    files = ("keycloak/admin-password", "vault/root-token")
    texts = [(directory / file).read_text(encoding="ascii") for file in files]
    rotator = read_settings(directory)["LEDGER_ROTATOR_DB_PASSWORD"]
    return [*texts, rotator, *passwords.values()]


def test_stage2_secrets_are_distinct_and_only_the_owner_reads_them(stage2: Path) -> None:
    settings = read_settings(stage2)
    values = known(stage2) + [value for name, value in settings.items() if "PASSWORD" in name][:5]
    assert len(set(values)) == len(values) == 3 + 8 + 5
    assert all(len(value) >= 32 for value in values)
    modes = {
        path.relative_to(stage2).as_posix(): stat.S_IMODE(path.stat().st_mode)
        for path in stage2.rglob("*")
        if path.is_file()
    }
    # 금고의 컨테이너는 이미지의 사용자로 돌아 루트 토큰을 그룹으로 읽는다. 공개 키만 모두 읽는다.
    assert {name: mode for name, mode in modes.items() if mode != 0o600} == {
        "vault/root-token": 0o640,
        "keys/jwks.json": 0o644,
    }
    assert (stage2 / "vault/root-token").stat().st_gid == int(settings["VAULT_GID"])
    for name in ("keycloak/realm.json", "keycloak/admin-password", "vault/expense-ledger.token"):
        assert (stage2 / name).stat().st_uid == int(settings["RUNTIME_UID"]), name
    for name in ("keycloak", "vault"):
        assert stat.S_IMODE((stage2 / name).stat().st_mode) == 0o700
    # 서비스의 토큰은 금고를 준비할 때 채운다. 비어 있으면 서비스가 뜨지 않는다.
    assert (stage2 / "vault/expense-ledger-writer.token").read_bytes() == b""


def test_stage2_realm_is_the_repository_file_with_passwords(stage2: Path) -> None:
    source = json.loads((SCRIPT.parents[1] / "keycloak/realm.json").read_bytes())
    # 저장소의 파일에는 비밀번호가 없다.
    assert "credentials" not in json.dumps(source) and "secret" not in json.dumps(source)
    made = json.loads((stage2 / "keycloak/realm.json").read_bytes())
    passwords = json.loads((stage2 / "keycloak/user-passwords.json").read_bytes())
    assert {user["username"]: user["credentials"][0]["value"] for user in made["users"]} == (
        passwords
    )
    for user in made["users"]:
        del user["credentials"], user["enabled"]
    [profile] = made.pop("components")["org.keycloak.userprofile.UserProfileProvider"]
    assert "owns" in profile["config"]["kc.user.profile.config"][0]
    assert made == source


def test_stage2_files_are_kept_and_the_service_tokens_are_not_emptied(stage2: Path) -> None:
    (stage2 / "vault/expense-ledger.token").write_text("given-by-the-vault\n", encoding="ascii")
    before = contents(stage2)
    assert run(stage2, "--stage2").returncode == 0
    assert contents(stage2) == before


def test_stage2_fills_in_a_directory_made_by_stage1(made: Path) -> None:
    before = read_settings(made)
    result = run(made, "--stage2")
    assert result.returncode == 0, result.stderr
    after = read_settings(made)
    assert after.keys() - before.keys() == {"LEDGER_ROTATOR_DB_PASSWORD", "VAULT_GID"}
    kept = [name for name in before if after[name] != before[name]]
    assert kept == []


def test_stage1_makes_nothing_of_stage2(made: Path) -> None:
    assert not {"LEDGER_ROTATOR_DB_PASSWORD", "VAULT_GID"} & read_settings(made).keys()
    assert not (made / "keycloak").exists() and not (made / "vault").exists()
