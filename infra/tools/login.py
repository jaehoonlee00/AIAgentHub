"""단계 2의 합성 사용자로 로그인해 토큰을 파일에 적는다. 화면이 없는 개발용 구성의 로그인이다.

    python3 infra/tools/login.py chat fin-kim infra/.local/stage2/fin-kim.token
    python3 infra/tools/login.py desk lead-park infra/.local/stage2/lead-park.token

chat의 토큰은 진입 API만, desk의 토큰은 승인 창구만 받는다. 5분 동안 산다. 비밀번호는
make up-stage2가 만든 파일(infra/.local/stage2/keycloak/user-passwords.json)에서 읽는다.
토큰을 화면에 내지 않는다.
"""

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / ".local/stage2"
CLIENTS = {"chat": "aiagenthub-chat", "desk": "aiagenthub-desk"}


def login(url: str, client: str, user: str, password: str) -> str:
    """접근 토큰. 받지 못하면 상태만 알린다. Keycloak의 답은 옮기지 않는다."""
    form = {"grant_type": "password", "client_id": CLIENTS[client]}
    form |= {"username": user, "password": password}
    body = urllib.parse.urlencode(form).encode()
    # 셸의 프록시 설정으로 비밀번호가 나가지 않게 한다.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    address = f"{url.rstrip('/')}/realms/aiagenthub/protocol/openid-connect/token"
    try:
        with opener.open(address, body, timeout=15) as response:
            return json.load(response)["access_token"]
    except urllib.error.HTTPError as error:
        raise SystemExit(f"로그인하지 못했다(HTTP {error.code})") from None
    except (OSError, ValueError, KeyError):
        raise SystemExit("Keycloak의 답을 받지 못했다. make up-stage2로 띄웠는지 본다") from None


def write_token(path: Path, token: str) -> None:
    """만든 사람만 읽는 파일로 적는다. 있던 파일은 갈음한다."""
    path.unlink(missing_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="ascii") as file:
        file.write(token + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="단계 2의 합성 사용자로 로그인한다")
    parser.add_argument("client", choices=sorted(CLIENTS), help="chat은 질문, desk는 승인")
    parser.add_argument("user", help="합성 사용자. 예: fin-kim, lead-park")
    parser.add_argument("file", type=Path, help="토큰을 적을 파일")
    port = os.environ.get("KEYCLOAK_PORT") or "18080"
    parser.add_argument("--url", default=f"http://127.0.0.1:{port}", help="Keycloak의 주소")
    parser.add_argument("--local-dir", type=Path, default=LOCAL, help="비밀의 디렉터리")
    options = parser.parse_args()
    try:
        text = (options.local_dir / "keycloak/user-passwords.json").read_text(encoding="utf-8")
    except OSError:
        raise SystemExit("비밀번호 파일이 없다. make up-stage2로 띄웠는지 본다") from None
    passwords = json.loads(text)
    if options.user not in passwords:
        raise SystemExit(f"그런 합성 사용자가 없다. 있는 것: {', '.join(sorted(passwords))}")
    token = login(options.url, options.client, options.user, passwords[options.user])
    write_token(options.file, token)
    print(f"{options.user}의 토큰을 {options.file}에 적었다. 5분 동안 산다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
