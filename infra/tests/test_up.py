"""infra/tools/up.sh가 docker compose를 부르는 순서를 본다. Docker 없이 돈다.

진짜 구성으로 두 컨테이너가 같은 새 파일을 보는지는 test_compose.py가 본다.
여기서는 가짜 compose.sh를 옆에 두고, 무엇을 어떤 순서로 부르는지와 실패했을 때의 일을 본다.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/up.sh"
CONFIG = "/etc/agentgateway/config.yaml"

# 부른 것을 적고, FAIL에 적힌 하위 명령이면 실패한다. exec에는 서비스마다 정해 준 글로 답한다.
FAKE = """#!/bin/sh
echo "$*" >> "$CALLS"
for word in "$@"; do
  case "$word" in
    build|stop|rm|up|logs|exec|restart|config) command=$word; break ;;
  esac
done
case " $FAIL " in *" $command "*) exit 1 ;; esac
if [ "$*" = "-p name config" ]; then
  printf 'networks:\n  name: other\nname: %s\nservices: {}\n' "$NAME"
elif [ "$command" = config ]; then
  printf '%s\n' expense-ledger expense-ledger-writer keycloak migrate openbao postgres runtime
fi
if [ "$command" = exec ]; then
  case "$*" in
    *" contract-check "*) [ -n "$SEEN_BY_CHECK" ] || exit 1; echo "$SEEN_BY_CHECK" ;;
    *) echo "$SEEN_BY_GATEWAY" ;;
  esac
fi
if [ "$command" = logs ]; then
  case "$*" in
    *" expense-ledger") version=$LEDGER; [ ! -f "$CALLS.restarted" ] || version=$AFTER ;;
    *" expense-ledger-writer") version=$WRITER; [ ! -f "$CALLS.restarted" ] || version=$AFTER ;;
    *) version=new ;;
  esac
  # 앞선 시작의 줄이 남아 있다. 마지막으로 시작할 때의 것만 보아야 한다.
  for v in older $version; do
    echo '{"event": "context.loaded", "package": "p", "version": "'"$v"'"}'
    echo '{"event": "service.started", "port": 1}'
  done
fi
if [ "$command" = restart ]; then touch "$CALLS.restarted"; fi
"""


@pytest.fixture
def tools(tmp_path: Path) -> Path:
    shutil.copy(SCRIPT, tmp_path / "up.sh")
    fake = tmp_path / "compose.sh"
    fake.write_text(FAKE, encoding="utf-8")
    fake.chmod(0o755)
    return tmp_path


def up(
    tools: Path, *options: str, **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    calls = tools / "calls"
    calls.write_text("", encoding="utf-8")
    settings = {"FAIL": "", "SEEN_BY_CHECK": "same", "SEEN_BY_GATEWAY": "same"}
    settings |= {"LEDGER": "new", "WRITER": "new", "AFTER": "new", "NAME": "name"} | env
    result = subprocess.run(
        [tools / "up.sh", *options, "-p", "name"],
        env=os.environ | settings | {"CALLS": str(calls)},
        capture_output=True,
        text=True,
    )
    return result, calls.read_text(encoding="utf-8").splitlines()


FAKE_VAULT = """#!/bin/sh
echo "vault $*" >> "$CALLS"
case " $FAIL " in *" vault "*) exit 1 ;; esac
"""


@pytest.fixture
def stage2(tools: Path) -> Path:
    """단계 2에서 부르는 둘도 가짜로 둔다. compose.sh가 불리면 드러나게 지운다."""
    (tools / "compose.sh").rename(tools / "stage2.sh")
    (tools / "vault.sh").write_text(FAKE_VAULT, encoding="utf-8")
    (tools / "vault.sh").chmod(0o755)
    return tools


def test_stage2_prepares_the_vault_before_the_ledger_services(stage2: Path) -> None:
    result, calls = up(stage2, "--stage2")
    assert result.returncode == 0, result.stderr
    # migrate가 돈 뒤에 금고를 준비하고, 그다음의 두 서비스가 migrate를 다시 돌리지 않는다.
    assert calls[:8] == [
        "-p name config",
        "-p name build",
        "-p name stop gateway",
        "-p name rm --stop --force gateway contract-check opa keycloak openbao runtime approvals"
        " console",
        "-p name config --services",
        "-p name up --detach --wait keycloak openbao postgres runtime",
        "vault prepare -p name",
        "-p name up --detach --wait --no-deps --force-recreate"
        " expense-ledger expense-ledger-writer",
    ]


@pytest.mark.parametrize("failing", ["up", "vault"])
def test_stage2_does_not_start_the_ledger_services_on_an_unprepared_vault(
    stage2: Path, failing: str
) -> None:
    result, calls = up(stage2, "--stage2", FAIL=failing)
    assert result.returncode == 1
    assert "띄우지 못했다" in result.stderr
    assert not [call for call in calls if "--no-deps" in call]
    assert f"{LOGS} keycloak openbao console api-hop" in calls
    assert ("금고를 준비하지 못했다" in result.stderr) == (failing == "vault")


@pytest.mark.parametrize(
    ("given", "said"),
    [({"NAME": "aiagenthub"}, "단계 1의 프로젝트 이름"), ({"FAIL": "config"}, "구성을 읽지 못해")],
)
def test_stage2_does_not_touch_anything_under_the_name_of_stage1(
    stage2: Path, given: dict[str, str], said: str
) -> None:
    """이름이 같으면 볼륨이 같다. 이름을 모를 때도 띄우지 않는다."""
    result, calls = up(stage2, "--stage2", **given)
    assert result.returncode == 1 and said in result.stderr
    assert calls == ["-p name config"]


def test_pair_is_removed_before_anything_is_started(tools: Path) -> None:
    result, calls = up(tools)
    assert result.returncode == 0, result.stderr
    # 공통 옵션은 하위 명령 앞에 그대로 간다.
    # gateway를 먼저 멈추고, 정책 엔진까지 셋을 지운 뒤에 띄운다.
    # 띄우는 명령은 서비스를 가리지 않는다.
    assert calls == [
        "-p name build",
        "-p name stop gateway",
        "-p name rm --stop --force gateway contract-check opa",
        "-p name up --detach --wait",
        f"-p name exec -T contract-check sha256sum {CONFIG}",
        f"-p name exec -T gateway sha256sum {CONFIG}",
        *VERSIONS,
    ]


VERSIONS = [
    f"-p name logs --no-log-prefix --no-color {service}"
    for service in ("contract-check", "expense-ledger", "expense-ledger-writer", "runtime")
]


@pytest.mark.parametrize(
    ("variable", "service"), [("LEDGER", "expense-ledger"), ("WRITER", "expense-ledger-writer")]
)
def test_service_with_an_old_package_is_restarted(tools: Path, variable: str, service: str) -> None:
    result, calls = up(tools, **{variable: "old"})
    assert result.returncode == 0, result.stderr
    # 판이 같은 runtime은 건드리지 않는다.
    assert calls[6:] == [
        *VERSIONS,
        f"-p name restart {service}",
        f"-p name up --detach --wait --no-deps {service}",
        *VERSIONS,
    ]


@pytest.mark.parametrize("env", [{"AFTER": "old"}, {"FAIL": "restart"}])
def test_package_that_stays_old_is_a_failure(tools: Path, env: dict[str, str]) -> None:
    result, calls = up(tools, LEDGER="old", **env)
    assert result.returncode == 1
    assert "확인하지 못했다. 같은 명령을 다시 부른다" in result.stderr
    assert calls[-1] == "-p name logs --tail 20 expense-ledger"


def test_failed_build_leaves_the_running_pair_alone(tools: Path) -> None:
    result, calls = up(tools, FAIL="build")
    assert result.returncode != 0
    assert calls == ["-p name build"]


@pytest.mark.parametrize("failing", ["stop", "rm"])
def test_nothing_is_started_when_the_pair_cannot_be_removed(tools: Path, failing: str) -> None:
    result, calls = up(tools, FAIL=failing)
    assert result.returncode != 0
    assert not [call for call in calls if " up " in call]


LOGS = (
    "-p name logs --tail 20 migrate expense-ledger expense-ledger-writer opa contract-check"
    " gateway approvals runtime"
)


def test_failed_start_shows_the_logs_and_still_compares(tools: Path) -> None:
    # runtime만 뜨지 못한 때처럼 둘은 떠 있을 수 있다. 같은 파일을 보면 그대로 둔다.
    result, calls = up(tools, FAIL="up")
    assert result.returncode == 1
    assert "띄우지 못했다" in result.stderr and "gateway를 멈췄다" not in result.stderr
    assert calls[4:] == [
        LOGS,
        f"-p name exec -T contract-check sha256sum {CONFIG}",
        f"-p name exec -T gateway sha256sum {CONFIG}",
    ]


@pytest.mark.parametrize(
    "seen",
    [
        {"SEEN_BY_CHECK": "old", "SEEN_BY_GATEWAY": "new"},
        {"SEEN_BY_CHECK": ""},
        {"FAIL": "up exec"},
    ],
)
def test_failed_start_stops_a_gateway_that_sees_another_file(
    tools: Path, seen: dict[str, str]
) -> None:
    result, calls = up(tools, **({"FAIL": "up"} | seen))
    assert result.returncode == 1
    assert "띄우지 못했다" in result.stderr and "gateway를 멈췄다" in result.stderr
    assert LOGS in calls and calls[-1] == "-p name stop gateway"


@pytest.mark.parametrize(
    "seen",
    [
        # 둘을 만드는 사이에 파일이 바꿔치기된 때
        {"SEEN_BY_CHECK": "old", "SEEN_BY_GATEWAY": "new"},
        # 한쪽에서 읽지 못한 때. 같다고 보지 않는다.
        {"SEEN_BY_CHECK": ""},
        {"SEEN_BY_CHECK": "", "SEEN_BY_GATEWAY": ""},
        {"FAIL": "exec"},
    ],
)
def test_gateway_is_stopped_when_the_pair_sees_different_files(
    tools: Path, seen: dict[str, str]
) -> None:
    result, calls = up(tools, **seen)
    assert result.returncode == 1
    assert "gateway를 멈췄다" in result.stderr
    assert calls[-1] == "-p name stop gateway"
