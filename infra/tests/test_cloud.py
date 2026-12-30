"""클라우드 세션용 구성과 넘기는 프로그램을 컨테이너로 확인한다. Docker가 필요하다."""

import json
import os
import secrets
import socket
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
IMAGE = os.environ.get("PYTHON_IMAGE") or "python:3.13.18-slim-trixie"
ASK = """
import socket, sys
s = socket.create_connection((sys.argv[1], int(sys.argv[2])), 5)
s.sendall(f"CONNECT {sys.argv[3]} HTTP/1.1\\r\\n\\r\\n".encode())
try:
    print(s.recv(100).split(b"\\r\\n")[0].decode())
except ConnectionError:
    print()
"""


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    return done.stdout.strip()


def config(*options: str) -> dict[str, Any]:
    env = os.environ | {"ENV_FILE": "", "LOCAL_DIR": "infra/.local/none", "MODEL_API_KEY": "k"}
    env |= {name: "x" for name in ("POSTGRES_PASSWORD", "RUNTIME_DB_PASSWORD", "SESSION_KEY")}
    env |= {name: "x" for name in ("LEDGER_READER_DB_PASSWORD", "TOOL_TOKEN_KEY_ID")}
    env |= {name: "x" for name in ("LEDGER_INTAKE_DB_PASSWORD", "LEDGER_WRITER_DB_PASSWORD")}
    env |= {"RUNTIME_UID": "10001", "CLOUD_RELAY_PORT": "18443", "CLOUD_CA_FILE": "/tmp/ca.crt"}
    command = [ROOT / "infra/tools/compose.sh", *options, "config", "--format", "json"]
    done = subprocess.run(command, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout)


def test_overlay_changes_only_runtime() -> None:
    base = config()
    cloud = config("-f", "infra/compose.cloud.yaml")
    runtime = cloud["services"].pop("runtime")
    before = base["services"].pop("runtime")
    assert cloud == base

    assert runtime["environment"] == before["environment"] | {
        "HTTPS_PROXY": "http://model-relay.host:18443",
        "NO_PROXY": "gateway,postgres,langfuse-web,localhost,127.0.0.1",
        "SSL_CERT_FILE": "/run/ca/ca-bundle.crt",
    }
    assert runtime["extra_hosts"] == ["model-relay.host=host-gateway"]
    mounts = [v for v in runtime["volumes"] if v not in before["volumes"]]
    assert [(v["source"], v["target"], v["read_only"]) for v in mounts] == [
        ("/tmp/ca.crt", "/run/ca/ca-bundle.crt", True)
    ]
    for key in ("environment", "extra_hosts", "volumes"):
        runtime.pop(key, None)
        before.pop(key, None)
    assert runtime == before


class Proxy:
    """세션의 프록시 자리. 루프백에서 듣고, 연결을 세고, 200을 준다."""

    def __init__(self) -> None:
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.heads: list[bytes] = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self) -> None:
        while True:
            try:
                connection, _ = self.server.accept()
            except OSError:
                return
            with connection:
                self.heads.append(connection.recv(1000))
                connection.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")


@pytest.fixture
def stage() -> Iterator[dict[str, Any]]:
    """runtime 자리, 다른 네트워크, 기본 브리지의 컨테이너와 넘기는 프로그램."""
    tag = f"aiagenthub-relay-test-{secrets.token_hex(4)}"
    names = {key: f"{tag}-{key}" for key in ("allowed", "same-host", "bridge")}
    proxy = Proxy()
    relay = None
    try:
        for network in ("a", "b"):
            docker("network", "create", f"{tag}-{network}")
        sleep = ["python", "-c", "import time; time.sleep(600)"]
        docker("run", "-d", "--name", names["allowed"], "--network", f"{tag}-a", IMAGE, *sleep)
        docker("run", "-d", "--name", names["same-host"], "--network", f"{tag}-b", IMAGE, *sleep)
        docker("run", "-d", "--name", names["bridge"], IMAGE, *sleep)
        gateway = "{{(index .IPAM.Config 0).Gateway}}"
        host = docker("network", "inspect", "bridge", "--format", gateway)
        with socket.create_server((host, 0)) as probe:
            port = probe.getsockname()[1]
        command = [sys.executable, ROOT / "infra/tools/model_relay.py", "--listen-host", host]
        command += ["--listen-port", str(port), "--upstream-port", str(proxy.port)]
        command += ["--allow", "model.example:443", "--network", f"{tag}-a"]
        command += ["--container", docker("inspect", "--format", "{{.Id}}", names["allowed"])]
        relay = subprocess.Popen(command, stderr=subprocess.PIPE, text=True)
        assert relay.stderr is not None
        assert "듣는 중" in relay.stderr.readline()
        yield {"names": names, "host": host, "port": port, "proxy": proxy, "relay": relay}
    finally:
        if relay is not None:
            relay.kill()
            relay.wait()
        proxy.server.close()
        subprocess.run(["docker", "rm", "-f", *names.values()], capture_output=True)
        for network in ("a", "b"):
            subprocess.run(["docker", "network", "rm", f"{tag}-{network}"], capture_output=True)


def ask(stage: dict[str, Any], who: str, target: str = "model.example:443") -> str:
    name = stage["names"][who]
    return docker("exec", name, "python", "-c", ASK, stage["host"], str(stage["port"]), target)


def test_only_the_named_container_reaches_the_proxy(stage: dict[str, Any]) -> None:
    assert ask(stage, "same-host") == ""
    assert ask(stage, "bridge") == ""
    assert stage["proxy"].heads == []

    assert ask(stage, "allowed", "other.example:443") == "HTTP/1.1 403 Forbidden"
    assert stage["proxy"].heads == []

    assert ask(stage, "allowed") == "HTTP/1.1 200 Connection Established"
    request = b"CONNECT model.example:443 HTTP/1.1\r\nHost: model.example:443\r\n\r\n"
    assert stage["proxy"].heads == [request]


def test_relay_ends_when_the_container_is_removed(stage: dict[str, Any]) -> None:
    docker("rm", "-f", stage["names"]["allowed"])
    assert stage["relay"].wait(timeout=15) == 0
    with pytest.raises(OSError), socket.create_connection((stage["host"], stage["port"]), 3):
        pass
