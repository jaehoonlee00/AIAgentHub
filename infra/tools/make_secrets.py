"""로컬에서 쓰는 DB 비밀번호, SESSION_KEY, 도구 토큰의 서명 키를 만든다.

    uv run python infra/tools/make_secrets.py [--stage2] [--new-tool-key] [디렉터리]

디렉터리(기본 infra/.local) 아래에 secrets.env, keys/tool-token.pem, keys/jwks.json을 둔다.
이미 있는 파일은 덮어쓰지 않는다. 약속은 contracts/common.md의 "서명 키"에 있다.
예전에 만든 secrets.env에 뒤에 생긴 비밀이 없으면 그 줄만 끝에 더한다. 있던 값은 그대로다.

--stage2는 단계 2의 구성이 쓰는 것을 더한다(기본 디렉터리는 infra/.local/stage2).
Keycloak의 관리자와 합성 사용자의 비밀번호, 읽어 들일 영역, 금고의 루트 토큰,
서비스의 금고 토큰이 놓일 빈 파일이다.
--new-tool-key는 도구 토큰의 키를 새 이름(kid)으로 다시 만든다. new_tool_key.sh가 부른다.
"""

import argparse
import json
import os
import re
import secrets
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

INFRA = Path(__file__).resolve().parents[1]
DEFAULT_DIRECTORY = INFRA / ".local"
STAGE2_DIRECTORY = DEFAULT_DIRECTORY / "stage2"
KEY_ID = "k1"
# 처음보다 뒤에 생긴 비밀. 예전에 만든 secrets.env에는 없을 수 있다.
ADDED_LATER = ("LEDGER_INTAKE_DB_PASSWORD", "LEDGER_WRITER_DB_PASSWORD")
# root로 만들 때 runtime을 돌릴 사용자. 이미지의 기본 사용자와 같다(infra/images/python.Dockerfile).
IMAGE_UID = 10001
# 금고에서 자격증명을 읽는 서비스. 토큰은 infra/tools/vault.sh prepare가 채운다.
VAULT_SERVICES = ("expense-ledger", "expense-ledger-writer")


def replace(path: Path, content: bytes, mode: int, owner: int | None = None) -> None:
    """있던 파일을 새 파일로 바꾼다. 다 쓴 뒤에 이름을 바꾸므로 반쪽 파일이 남지 않는다."""
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
        os.chmod(temporary, mode)
        if owner is not None:
            os.chown(temporary, owner, -1)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def create(path: Path, content: bytes, mode: int, owner: int | None = None) -> bool:
    """없을 때만 만든다. 다 쓴 뒤에 이름을 붙이므로 중간에 끊겨도 반쪽 파일이 남지 않는다."""
    if path.exists():
        return False
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(content)
        os.chmod(temporary, mode)
        if owner is not None:
            os.chown(temporary, owner, -1)
        os.link(temporary, path)
    except FileExistsError:
        return False
    finally:
        os.unlink(temporary)
    return True


def add_missing(path: Path, settings: dict[str, str]) -> list[str]:
    """있는 secrets.env에 없는 이름의 줄만 끝에 더한다. 더한 이름을 돌려준다.

    M3에서 DB 역할이 둘 늘었다. 그 전에 만든 파일로 띄우면 migrate가 비밀번호를 받지 못한다.
    새 파일을 다 쓴 뒤에 이름을 바꾸므로 중간에 끊겨도 반쪽 파일이 남지 않는다.
    """
    text = path.read_text(encoding="utf-8")
    present = {line.split("=", 1)[0] for line in text.splitlines() if "=" in line}
    missing = {name: value for name, value in settings.items() if name not in present}
    if not missing:
        return []
    if text and not text.endswith("\n"):
        text += "\n"
    text += "".join(f"{name}={value}\n" for name, value in missing.items())
    replace(path, text.encode(), 0o600)
    return list(missing)


def new_private_key() -> bytes:
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def public_keys(pem: bytes, key_id: str) -> bytes:
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise SystemExit("tool-token.pem이 ES256 개인 키가 아니다")
    public = ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwks = {"keys": [{**public, "kid": key_id, "use": "sig", "alg": "ES256"}]}
    return json.dumps(jwks, indent=2).encode() + b"\n"


def read_settings(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def new_tool_key(directory: Path, owner: int | None) -> str:
    """도구 토큰의 키를 다시 만든다. 새 이름을 돌려준다(contracts/gateway/README.md).

    개인 키, 이름, 공개 키의 순서로 바꾼다. 도중에 끊기면 셋이 맞지 않아 다음에 부를 때 알려진다.
    이 명령을 다시 부르면 셋이 모두 새것이 된다.
    """
    path = directory / "secrets.env"
    current = read_settings(path)["TOOL_TOKEN_KEY_ID"]
    found = re.fullmatch(r"k([1-9][0-9]*)", current)
    if not found:
        sys.exit("secrets.env의 TOOL_TOKEN_KEY_ID가 k1, k2 같은 꼴이 아니다")
    key_id = f"k{int(found[1]) + 1}"
    pem = new_private_key()
    replace(directory / "keys/tool-token.pem", pem, 0o600, owner)
    text = path.read_text(encoding="utf-8")
    line = f"TOOL_TOKEN_KEY_ID={current}"
    text = "".join(
        f"TOOL_TOKEN_KEY_ID={key_id}\n" if row.rstrip("\n") == line else row
        for row in text.splitlines(keepends=True)
    )
    replace(path, text.encode(), 0o600)
    replace(directory / "keys/jwks.json", public_keys(pem, key_id), 0o644)
    return key_id


def realm(passwords: dict[str, str]) -> bytes:
    """Keycloak이 뜰 때 읽을 영역. 저장소의 두 파일에 사용자의 비밀번호를 더한다."""
    content = json.loads((INFRA / "keycloak/realm.json").read_text(encoding="utf-8"))
    profile = json.loads((INFRA / "keycloak/user-profile.json").read_text(encoding="utf-8"))
    content["components"] = {
        "org.keycloak.userprofile.UserProfileProvider": [
            {
                "providerId": "declarative-user-profile",
                "config": {"kc.user.profile.config": [json.dumps(profile, ensure_ascii=False)]},
            }
        ]
    }
    for user in content["users"]:
        password = {"type": "password", "value": passwords[user["username"]], "temporary": False}
        user |= {"enabled": True, "credentials": [password]}
    return json.dumps(content, ensure_ascii=False, indent=2).encode() + b"\n"


def make_stage2(directory: Path, owner: int | None) -> list[str]:
    """단계 2의 파일. 만든 것의 이름을 돌려준다.

    영역은 부를 때마다 다시 만든다. 저장소의 파일에서 사용자나 역할을 고치면 다음에 띄울 때 쓰인다.
    """
    keycloak, vault = directory / "keycloak", directory / "vault"
    for path in (keycloak, vault):
        path.mkdir(mode=0o700, exist_ok=True)
    made = []
    if create(keycloak / "admin-password", secrets.token_hex(32).encode(), 0o600, owner):
        made.append("keycloak/admin-password")
    # 사람이 로그인할 때 보는 파일이다. 컨테이너에 붙이지 않는다.
    passwords_file = keycloak / "user-passwords.json"
    users = json.loads((INFRA / "keycloak/realm.json").read_text(encoding="utf-8"))["users"]
    passwords = json.loads(passwords_file.read_bytes()) if passwords_file.exists() else {}
    missing = [user["username"] for user in users if user["username"] not in passwords]
    if missing:
        passwords |= {name: secrets.token_urlsafe(24) for name in missing}
        replace(passwords_file, json.dumps(passwords, indent=2).encode() + b"\n", 0o600)
        made.append("keycloak/user-passwords.json")
    replace(keycloak / "realm.json", realm(passwords), 0o600, owner)

    # 금고는 이미지의 사용자로 돌고 이 파일을 그룹으로 읽는다. 디렉터리는 만든 사람만 연다.
    root_token = vault / "root-token"
    if create(root_token, secrets.token_hex(32).encode(), 0o640):
        if owner is not None:
            os.chown(root_token, -1, IMAGE_UID)
        made.append("vault/root-token")
    for service in VAULT_SERVICES:
        # 비어 있으면 서비스가 뜨지 않는다. 금고를 준비한 뒤에야 뜨게 하려는 것이다.
        if create(vault / f"{service}.token", b"", 0o600, owner):
            made.append(f"vault/{service}.token")
    return made


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("directory", nargs="?", type=Path)
    parser.add_argument("--stage2", action="store_true", help="단계 2의 구성이 쓰는 것을 더한다")
    parser.add_argument("--new-tool-key", action="store_true", help="도구 토큰의 키를 다시 만든다")
    options = parser.parse_args()
    stage2: bool = options.stage2
    directory: Path = options.directory or (STAGE2_DIRECTORY if stage2 else DEFAULT_DIRECTORY)

    keys = directory / "keys"
    for path in (directory, keys):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)

    # 컨테이너가 개인 키를 읽으려면 파일의 주인과 runtime의 사용자가 같아야 한다.
    # runtime을 root로 돌리지 않으려고, root가 만들 때는 파일의 주인을 바꾼다.
    is_root = os.getuid() == 0
    runtime_uid = IMAGE_UID if is_root else os.getuid()
    settings = {
        "POSTGRES_PASSWORD": secrets.token_hex(32),
        "RUNTIME_DB_PASSWORD": secrets.token_hex(32),
        "LEDGER_READER_DB_PASSWORD": secrets.token_hex(32),
        "LEDGER_INTAKE_DB_PASSWORD": secrets.token_hex(32),
        "LEDGER_WRITER_DB_PASSWORD": secrets.token_hex(32),
        "SESSION_KEY": secrets.token_hex(32),
        "TOOL_TOKEN_KEY_ID": KEY_ID,
        "RUNTIME_UID": str(runtime_uid),
    }
    added_later = [*ADDED_LATER]
    if stage2:
        # 단계 1이 만든 디렉터리를 받아도 모자란 채로 두지 않는다.
        added_later += ["LEDGER_ROTATOR_DB_PASSWORD", "VAULT_GID"]
        settings |= {
            "LEDGER_ROTATOR_DB_PASSWORD": secrets.token_hex(32),
            # 금고의 컨테이너가 루트 토큰의 파일을 읽을 그룹(infra/compose.stage2.yaml)
            "VAULT_GID": str(IMAGE_UID if is_root else os.getgid()),
        }
    text = "# infra/tools/make_secrets.py가 만들었다. 커밋하지 않는다.\n"
    text += "".join(f"{name}={value}\n" for name, value in settings.items())

    private_path, public_path = keys / "tool-token.pem", keys / "jwks.json"
    created = []
    if create(directory / "secrets.env", text.encode(), 0o600):
        created.append("secrets.env")
    else:
        later = {name: settings[name] for name in added_later}
        created += [
            f"secrets.env의 {name}" for name in add_missing(directory / "secrets.env", later)
        ]
    key_owner = runtime_uid if is_root else None
    if options.new_tool_key and private_path.exists():
        print(f"도구 토큰의 새 키: {new_tool_key(directory, key_owner)}")
    if create(private_path, new_private_key(), 0o600, key_owner):
        created.append("keys/tool-token.pem")
    # 비밀과 키를 서로 다른 사용자가 만들면 runtime이 키를 읽지 못한다.
    owner = private_path.stat().st_uid
    written = read_settings(directory / "secrets.env")
    if written.get("RUNTIME_UID") != str(owner):
        sys.exit(f"개인 키의 주인({owner})이 secrets.env의 RUNTIME_UID와 다르다")
    expected = public_keys(private_path.read_bytes(), written["TOOL_TOKEN_KEY_ID"])
    # 공개 키는 게이트웨이의 사용자도 읽는다.
    if create(public_path, expected, 0o644):
        created.append("keys/jwks.json")
    elif json.loads(public_path.read_bytes()) != json.loads(expected):
        sys.exit(
            f"개인 키와 공개 키가 서로 맞지 않는다. {keys}를 지우고 다시 만들거나,"
            " 키를 다시 만드는 명령(infra/tools/new_tool_key.sh)을 다시 부른다"
        )

    if stage2:
        created += make_stage2(directory, key_owner)

    print(f"{directory}: " + (f"만들었다: {', '.join(created)}" if created else "이미 있다"))


if __name__ == "__main__":
    main()
