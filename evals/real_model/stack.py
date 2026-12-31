"""평가 구성. 띄워 둔 개발용 구성(make up, 클라우드 세션에서는 infra/tools/cloud.sh up)을 세 구성을
돌릴 수 있게 바꾼다. 덧붙이는 것은 compose.eval.yaml에 있다.

- M2 구성과 기준선 구성은 한 스택에서 에이전트만 다르다(expense-agent, expense-baseline).
- 바꾼 판의 구성은 컨텍스트 패키지의 사본에서 "잔액"이 가리키는 지표를 바꾸고, 패키지를 읽는 네
  서비스와 gateway를 함께 새로 만든 것이다. 저장소의 packages/context/는 고치지 않는다.
- 승인 창구, 실행 서비스, 정책 엔진은 개발용 구성의 것을 쓴다. 정책은 시작할 때 한 번 읽으므로 새로
  만들고, 실행 서비스는 패키지를 읽으므로 함께 새로 만든다.
- 시작할 때와 전용을 신청하는 세션마다 원장을 처음으로 되돌린다. 신청과 전용의 줄이 모두 지워진다.
- gateway와 contract-check는 늘 함께 새로 만들고 둘이 보는 설정을 견준다(ADR-T045-01). 중간에
  실패해도 견주고, 다르거나 읽지 못하면 gateway를 멈춘다.

평가가 끝나도 평가 구성으로 떠 있다. 개발용 구성으로 되돌리려면 띄울 때 쓴 명령을 다시 부른다.
"""

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import yaml
from aiagenthub_context import load_packages
from aiagenthub_evals import ledger
from aiagenthub_evals.approvals import ApprovalDesk
from aiagenthub_evals.logs import log_events

from evals.real_model.criteria import CHANGED

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
MODEL_VARIABLES = ("MODEL_BASE_URL", "MODEL_NAME", "MODEL_API_KEY")
LOCAL = ROOT / "infra/.local/real-model"
AGENT_DEFS = LOCAL / "agent-defs"
CONTEXT_PACKAGES = LOCAL / "context-packages"
PACKAGE = "finance-budget"
OVERLAY = "evals/real_model/compose.eval.yaml"
CLOUD_OVERLAY = "infra/compose.cloud.yaml"
GATEWAY_CONFIG = ROOT / "services/gateway/config.test.yaml"
CONFIG_IN_CONTAINER = "/etc/agentgateway/config.yaml"
# 컨텍스트 패키지를 시작할 때 한 번 읽는 서비스
READERS = ("expense-ledger", "expense-ledger-writer", "contract-check", "runtime")
TRACES = "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"
RELAY = re.compile(r"http://model-relay\.host:(\d{1,5})")


class CannotRun(Exception):
    """띄운 것이 없거나 설정이 없어 시작하지 못한다."""


def compose(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [ROOT / "infra/tools/compose.sh", *args],
        env=os.environ | (env or {}),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


def find_runtime() -> tuple[str, str]:
    """떠 있는 runtime의 주소와, 그것이 실제로 쓰는 모델 이름.

    이 셸의 값은 띄울 때와 다를 수 있어 컨테이너에 묻는다. 키와 엔드포인트 주소는 묻지 않는다.
    """
    name = compose("exec", "-T", "runtime", "printenv", "MODEL_NAME")
    port = compose("port", "runtime", "8000")
    if name.returncode == 0 and port.returncode == 0:
        return f"http://{port.stdout.strip()}", name.stdout.strip()
    if missing := missing_variables():
        raise CannotRun(
            f"모델 설정이 없다: {', '.join(missing)}. 셸이나 .env에 넣고 make up으로 띄운다"
        )
    raise CannotRun("runtime이 떠 있지 않다. Docker를 확인하고 make up으로 띄운다")


def missing_variables() -> list[str]:
    """셸과 .env 어디에도 값이 없는 모델 변수의 이름."""
    text = ENV_FILE.read_text(encoding="utf-8") if ENV_FILE.is_file() else ""
    return [
        name
        for name in MODEL_VARIABLES
        # 셸에 있으면 빈 값이어도 .env보다 앞선다.
        if not (
            os.environ[name]
            if name in os.environ
            else re.search(rf"^{name}=[ \t\"']*[^\s\"'#]", text, re.M)
        )
    ]


def balance_means_execution(package: dict[str, Any]) -> None:
    """AC-M2-07의 변경. "잔액"이 가리키는 지표를 집행 잔액으로 바꾼다."""
    package["terms"]["balance"]["metric"] = "execution_balance"


class EvalStack:
    """평가 구성으로 바꾼 개발용 구성."""

    def __init__(self) -> None:
        self._files: list[str] = []
        self._env = {
            "EVAL_AGENT_DEFS_DIR": str(AGENT_DEFS),
            "CONTEXT_PACKAGES_DIR": str(CONTEXT_PACKAGES),
        }
        self._cloud = False
        self._changed = False
        # 띄워 둔 구성을 건드리기 시작했는지. 그 뒤에는 어떻게 끝나든 평가 구성일 수 있다.
        self.touched = False

    def start(self) -> None:
        """떠 있는 구성에 평가 구성을 덧붙인다. runtime은 새로 만들어지므로 돌던 실행은 끊긴다."""
        # runtime을 새로 만들 때 Compose가 모델 설정을 셸이나 .env에서 다시 읽는다.
        if missing := missing_variables():
            raise CannotRun(
                f"모델 설정이 없다: {', '.join(missing)}. 띄울 때 쓴 값을 셸이나 .env에 넣는다"
            )
        self._find_cloud()
        if compose("exec", "-T", "runtime", "printenv", TRACES).stdout.strip():
            raise CannotRun(
                "runtime이 트레이스를 보내도록 떠 있다(Langfuse). 새로 만들면 그 설정을 잃는다. "
                "make up이나 infra/tools/cloud.sh up으로 띄운 구성에서 돌린다"
            )
        ours = {path.name for path in (ROOT / "packages/agent-defs").iterdir()}
        if same := sorted(ours & {path.name for path in (ROOT / "evals/agent-defs").iterdir()}):
            # 사본에서는 뒤에 옮긴 것이 덮는다. M2 구성은 운영 정의 그대로여야 한다.
            raise CannotRun(f"운영 에이전트와 이름이 같은 시험용 정의가 있다: {', '.join(same)}")
        refill(AGENT_DEFS, ROOT / "packages/agent-defs", ROOT / "evals/agent-defs")
        refill(CONTEXT_PACKAGES, ROOT / "packages/context")
        self._files = [*(["-f", CLOUD_OVERLAY] if self._cloud else []), "-f", OVERLAY]
        self.touched = True
        self._recreate()
        self.reset_ledger()

    def use(self, configuration: str) -> str:
        """구성에 맞는 패키지를 서비스가 읽게 하고 그 판을 돌려준다."""
        if (configuration == CHANGED) != self._changed:
            refill(CONTEXT_PACKAGES, ROOT / "packages/context")
            if configuration == CHANGED:
                path = CONTEXT_PACKAGES / PACKAGE / "package.yaml"
                content = yaml.safe_load(path.read_text(encoding="utf-8"))
                balance_means_execution(content)
                text = yaml.dump(content, Dumper=_PlainDumper, allow_unicode=True, sort_keys=False)
                path.write_text(text, encoding="utf-8")
            self._changed = configuration == CHANGED
            # 패키지는 contract-check도 읽는다. 그것만 다시 시작하면 gateway와 규칙이 갈릴 수 있어
            # (ADR-T045-01) 처음과 같이 둘을 함께 새로 만든다.
            self._recreate()
        return self.package_version()

    def _recreate(self) -> None:
        """gateway와 contract-check를 함께, 패키지를 읽는 서비스를 모두 새로 만들고 확인한다.

        infra/tools/up.sh와 같은 순서다. 옛 규칙의 gateway가 새 규칙의 contract-check에 묻지 않게
        gateway를 먼저 멈춘다. 어디서 실패하든 둘이 시험 설정을 보는지 견주고, 다르거나 읽지 못하면
        gateway를 멈춘다. 갈린 규칙으로 떠 있는 채 끝나지 않는다.
        """
        problem: BaseException | None = None
        try:
            self._run("stop", "gateway")
            self._run("rm", "--stop", "--force", "gateway", "contract-check")
            # 앞선 평가가 바꾼 판에서 끊겼을 수 있다. 패키지를 읽는 서비스는 늘 새로 만든다.
            self._up("--force-recreate", "opa", "gateway", *READERS)
        except BaseException as error:
            problem = error
            raise
        finally:
            if not self._same_config():
                stopped = compose(*self._files, "stop", "gateway", env=self._env).returncode == 0
                done = "gateway를 멈췄다" if stopped else "gateway를 멈추지 못했다. 손으로 멈춘다"
                # 까닭을 찾을 수 있게 앞선 실패의 글을 잇는다.
                why = f"\n{problem}" if isinstance(problem, CannotRun) else ""
                raise CannotRun(
                    f"gateway와 contract-check가 {GATEWAY_CONFIG.name}을 보는지 확인하지 못했다. "
                    f"{done}. 띄울 때 쓴 명령을 다시 부른 뒤 평가를 다시 돌린다{why}"
                )
        self._check()

    def _same_config(self) -> bool:
        """두 컨테이너가 보는 설정이 지금의 시험 설정과 같은지. 읽지 못하면 다르다고 본다."""
        try:
            expected = hashlib.sha256(GATEWAY_CONFIG.read_bytes()).hexdigest()
        except OSError:
            return False
        for service in ("gateway", "contract-check"):
            command = ("exec", "-T", service, "sha256sum", CONFIG_IN_CONTAINER)
            seen = compose(*self._files, *command, env=self._env)
            if seen.returncode != 0 or seen.stdout.split()[:1] != [expected]:
                return False
        return True

    def restore(self) -> None:
        """바꾼 판으로 떠 있으면 원본의 판으로 되돌린다. 평가 구성은 그대로 둔다."""
        if self._changed:
            self.use("")

    @property
    def desk(self) -> ApprovalDesk:
        """승인 창구. 승인권자의 이름은 부를 때마다 준다."""
        port = compose("port", "approvals", "8010")
        if port.returncode != 0 or not port.stdout.strip():
            raise CannotRun("승인 창구가 떠 있지 않다. 띄울 때 쓴 명령을 다시 부른다")
        return ApprovalDesk(f"http://{port.stdout.strip()}")

    def reset_ledger(self) -> None:
        """신청과 전용을 모두 지운다(make reset-ledger와 같은 명령)."""
        reset = ("python", "-m", "aiagenthub_db.reset_transfers")
        self._run("run", "--rm", "--no-deps", "-T", "migrate", *reset)

    def transfer_requests(self, session_id: str) -> list[dict[str, Any]]:
        """그 세션에서 접수된 신청 줄. 접수한 순서다."""
        psql = 'psql -v ON_ERROR_STOP=1 -At -U "$POSTGRES_USER" -c "$1" "$POSTGRES_DB"'
        query = ("exec", "-T", "postgres", "sh", "-c", psql, "sh", ledger.REQUESTS_QUERY)
        rows = ledger.read_rows(self._run(*query).stdout)
        return [row for row in rows if row["session_id"] == session_id]

    def package_version(self) -> str:
        return load_packages(CONTEXT_PACKAGES)[PACKAGE].version

    def _find_cloud(self) -> None:
        """cloud.sh로 띄운 구성인지. 그렇다면 runtime을 다시 만들 때 같은 것을 덧붙인다."""
        proxy = compose("exec", "-T", "runtime", "printenv", "HTTPS_PROXY").stdout.strip()
        if relay := RELAY.fullmatch(proxy):
            state = os.environ.get("CLOUD_STATE_DIR", "infra/.local/cloud")
            self._cloud = True
            self._env |= {"CLOUD_RELAY_PORT": relay[1], "CLOUD_CA_FILE": f"{state}/ca-bundle.crt"}

    def _check(self) -> None:
        """네 서비스가 사본의 판을 읽었는지 본다. 클라우드 세션이면 모델 길도 다시 잇는다."""
        version = self.package_version()
        for service in READERS:
            logs = self._run("logs", "--no-log-prefix", "--no-color", service).stdout
            loaded = log_events(logs, "context.loaded")
            if not loaded or loaded[-1]["version"] != version:
                raise CannotRun(f"{service}가 읽은 패키지의 판이 사본과 다르다")
        if self._cloud:
            # 넘기는 프로그램은 runtime 컨테이너에 묶여 있다. 새로 만들었으므로 다시 띄운다.
            sync = subprocess.run(
                [ROOT / "infra/tools/cloud.sh", "sync"],
                env=os.environ | self._env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )
            if sync.returncode != 0:
                raise CannotRun(f"infra/tools/cloud.sh sync가 실패했다\n{sync.stderr[-2000:]}")

    def _up(self, *services: str) -> None:
        # --no-deps가 없으면 migrate가 다시 돈다. --no-build로 띄울 때 만든 이미지를 그대로 쓴다.
        self._run("up", "--detach", "--wait", "--no-deps", "--no-build", *services)

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = compose(*self._files, *args, env=self._env)
        if result.returncode != 0:
            raise CannotRun(f"docker compose {args[0]}이(가) 실패했다\n{result.stderr[-2000:]}")
        return result


class _PlainDumper(yaml.SafeDumper):
    """같은 값을 두 번 써도 앵커와 별칭을 만들지 않는다. 패키지를 읽는 쪽이 받지 않는다."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def refill(directory: Path, *sources: Path) -> None:
    """디렉터리를 비우고 sources의 사본으로 채운다. 디렉터리 자체는 지우지 않는다."""
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.iterdir():
        shutil.rmtree(old) if old.is_dir() else old.unlink()
    for source in sources:
        shutil.copytree(source, directory, dirs_exist_ok=True)
    # 컨테이너의 사용자가 읽을 수 있어야 한다.
    for path in [directory, *directory.rglob("*")]:
        path.chmod(0o755 if path.is_dir() else 0o644)
