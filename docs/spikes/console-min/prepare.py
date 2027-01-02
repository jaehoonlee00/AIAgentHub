"""버릴 코드. 단계 2의 종단 시험 구성에 콘솔을 덧붙이고 Keycloak에 화면 로그인을 연다.

uv run python docs/spikes/console-min/prepare.py up       # 시험 구성을 새로 띄우고 덧붙인다
uv run python docs/spikes/console-min/prepare.py attach   # 떠 있는 것에 덧붙이기만 한다
uv run python docs/spikes/console-min/prepare.py down
"""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "evals/e2e"))

import conftest  # noqa: E402
from aiagenthub_evals import scenarios_m3  # noqa: E402

OVERLAY = ("-f", "docs/spikes/console-min/compose.yaml")
NEW = ("console", "api-hop", "console-flat", "nginx")
MOVED = ("runtime", "approvals", "keycloak")
REDIRECTS = ["http://127.0.0.1:18020/callback", "http://127.0.0.1:18020/browser"]


def set_client(stack: conftest.Stack, client_id: str, **changes: object) -> None:
    manage = stack.keycloak._manage
    [client] = manage("GET", f"/clients?clientId={client_id}")
    attributes = client.get("attributes", {}) | dict(changes.pop("attributes", {}))  # type: ignore
    manage("PUT", f"/clients/{client['id']}", client | {"attributes": attributes} | changes)


def open_screen_login(stack: conftest.Stack) -> None:
    """infra/keycloak/realm.json에 들어갈 변경을 띄운 영역에만 한다."""
    for client_id in ("aiagenthub-chat", "aiagenthub-desk"):
        set_client(
            stack,
            client_id,
            standardFlowEnabled=True,
            redirectUris=REDIRECTS,
            webOrigins=["http://127.0.0.1:18020"],  # 나 방식이 토큰 주소를 부르는 데만 필요하다
            attributes={
                "pkce.code.challenge.method": "S256",
                "post.logout.redirect.uris": "http://127.0.0.1:18020/",
            },
        )


def main(action: str) -> None:
    # drive.cjs가 로그인 화면에 넣을 비밀번호. 합성 사용자의 것이고 저장소 밖에 둔다.
    path = Path(os.environ.get("SPIKE_DIR", "/tmp")) / "console-people.json"
    path.unlink(missing_ok=True)
    stack = conftest.Stack(2)
    if action == "down":
        stack._run(*OVERLAY, "down", "--volumes", "--remove-orphans", "--timeout", "5")
        return
    if action == "up":
        stack.start()
    stack._run(*OVERLAY, "up", "--detach", "--wait", "--no-deps", *MOVED)
    stack._run(*OVERLAY, "up", "--detach", "--no-deps", "--force-recreate", *NEW)
    open_screen_login(stack)
    stack.delay_tool("get_budget_status", 2)  # 이벤트 사이를 벌려 모였다 오는지 본다
    script = scenarios_m3.conversation("조회", "신청")
    stack.model.write_script(script)
    path.touch(mode=0o600, exist_ok=False)
    given = json.loads((stack.local / "keycloak/user-passwords.json").read_text(encoding="utf-8"))
    path.write_text(json.dumps(given), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
