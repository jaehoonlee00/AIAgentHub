"""로컬에서 쓰는 DB 비밀번호, SESSION_KEY, 도구 토큰의 서명 키를 만든다.

    uv run python infra/tools/make_secrets.py [디렉터리]

디렉터리(기본 infra/.local) 아래에 secrets.env, keys/tool-token.pem, keys/jwks.json을 둔다.
이미 있는 파일은 덮어쓰지 않는다. 약속은 contracts/common.md의 "서명 키"에 있다.
예전에 만든 secrets.env에 뒤에 생긴 비밀이 없으면 그 줄만 끝에 더한다. 있던 값은 그대로다.
"""

import argparse
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

DEFAULT_DIRECTORY = Path(__file__).resolve().parents[1] / ".local"
KEY_ID = "k1"
# 처음보다 뒤에 생긴 비밀. 예전에 만든 secrets.env에는 없을 수 있다.
ADDED_LATER = ("LEDGER_INTAKE_DB_PASSWORD", "LEDGER_WRITER_DB_PASSWORD")
# root로 만들 때 runtime을 돌릴 사용자. 이미지의 기본 사용자와 같다(infra/images/python.Dockerfile).
IMAGE_UID = 10001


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
    descriptor, temporary = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(text.encode())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise
    return list(missing)


def new_private_key() -> bytes:
    return ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )


def public_keys(pem: bytes) -> bytes:
    key = serialization.load_pem_private_key(pem, password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise SystemExit("tool-token.pem이 ES256 개인 키가 아니다")
    public = ECAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwks = {"keys": [{**public, "kid": KEY_ID, "use": "sig", "alg": "ES256"}]}
    return json.dumps(jwks, indent=2).encode() + b"\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("directory", nargs="?", type=Path, default=DEFAULT_DIRECTORY)
    directory: Path = parser.parse_args().directory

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
    text = "# infra/tools/make_secrets.py가 만들었다. 커밋하지 않는다.\n"
    text += "".join(f"{name}={value}\n" for name, value in settings.items())

    private_path, public_path = keys / "tool-token.pem", keys / "jwks.json"
    created = []
    if create(directory / "secrets.env", text.encode(), 0o600):
        created.append("secrets.env")
    else:
        later = {name: settings[name] for name in ADDED_LATER}
        created += [
            f"secrets.env의 {name}" for name in add_missing(directory / "secrets.env", later)
        ]
    if create(private_path, new_private_key(), 0o600, runtime_uid if is_root else None):
        created.append("keys/tool-token.pem")
    # 비밀과 키를 서로 다른 사용자가 만들면 runtime이 키를 읽지 못한다.
    owner = private_path.stat().st_uid
    if f"RUNTIME_UID={owner}" not in (directory / "secrets.env").read_text().splitlines():
        sys.exit(f"개인 키의 주인({owner})이 secrets.env의 RUNTIME_UID와 다르다")
    expected = public_keys(private_path.read_bytes())
    # 공개 키는 게이트웨이의 사용자도 읽는다.
    if create(public_path, expected, 0o644):
        created.append("keys/jwks.json")
    elif json.loads(public_path.read_bytes()) != json.loads(expected):
        sys.exit(f"개인 키와 공개 키가 서로 맞지 않는다. {keys}를 지우고 다시 만든다")

    print(f"{directory}: " + (f"만들었다: {', '.join(created)}" if created else "이미 있다"))


if __name__ == "__main__":
    main()
