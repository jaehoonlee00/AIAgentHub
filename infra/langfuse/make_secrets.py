"""Langfuse의 비밀과 첫 사용자, 프로젝트 키를 만든다. 이미 있으면 그대로 둔다.

python3 infra/langfuse/make_secrets.py [출력 디렉터리]
"""

import base64
import secrets
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote

DEFAULT_DIR = Path(__file__).resolve().parent / ".local"

# 하네스는 Compose의 observe 네트워크에서 이 주소로 보낸다.
TRACES_ENDPOINT = "http://langfuse-web:3000/api/public/otel/v1/traces"


def build_files() -> dict[str, dict[str, str]]:
    """파일 이름마다 담을 변수. 서비스는 자기에게 필요한 파일만 받는다."""
    postgres_password = secrets.token_hex(24)
    clickhouse_password = secrets.token_hex(24)
    valkey_password = secrets.token_hex(24)
    s3_access_key = secrets.token_hex(10)
    s3_secret_key = secrets.token_hex(24)
    public_key = f"pk-lf-{uuid.uuid4()}"
    secret_key = f"sk-lf-{uuid.uuid4()}"
    basic = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()

    return {
        "postgres.env": {
            "POSTGRES_USER": "langfuse",
            "POSTGRES_PASSWORD": postgres_password,
            "POSTGRES_DB": "langfuse",
        },
        "clickhouse.env": {
            "CLICKHOUSE_USER": "langfuse",
            "CLICKHOUSE_PASSWORD": clickhouse_password,
        },
        "valkey.env": {"VALKEY_PASSWORD": valkey_password},
        "seaweedfs.env": {
            "AWS_ACCESS_KEY_ID": s3_access_key,
            "AWS_SECRET_ACCESS_KEY": s3_secret_key,
        },
        # langfuse-web과 langfuse-worker가 함께 쓴다.
        "server.env": {
            "DATABASE_URL": (
                f"postgresql://langfuse:{postgres_password}@langfuse-postgres:5432/langfuse"
            ),
            "SALT": secrets.token_hex(32),
            "ENCRYPTION_KEY": secrets.token_hex(32),
            "CLICKHOUSE_USER": "langfuse",
            "CLICKHOUSE_PASSWORD": clickhouse_password,
            "REDIS_AUTH": valkey_password,
            "LANGFUSE_S3_EVENT_UPLOAD_ACCESS_KEY_ID": s3_access_key,
            "LANGFUSE_S3_EVENT_UPLOAD_SECRET_ACCESS_KEY": s3_secret_key,
            "LANGFUSE_S3_MEDIA_UPLOAD_ACCESS_KEY_ID": s3_access_key,
            "LANGFUSE_S3_MEDIA_UPLOAD_SECRET_ACCESS_KEY": s3_secret_key,
        },
        # 화면 로그인에 쓰는 이메일과 비밀번호가 여기에 있다.
        "web.env": {
            "NEXTAUTH_SECRET": secrets.token_hex(32),
            "LANGFUSE_INIT_ORG_ID": "aiagenthub",
            "LANGFUSE_INIT_ORG_NAME": "AIAgentHub",
            "LANGFUSE_INIT_PROJECT_ID": "aiagenthub",
            "LANGFUSE_INIT_PROJECT_NAME": "AIAgentHub",
            "LANGFUSE_INIT_PROJECT_PUBLIC_KEY": public_key,
            "LANGFUSE_INIT_PROJECT_SECRET_KEY": secret_key,
            "LANGFUSE_INIT_USER_NAME": "admin",
            "LANGFUSE_INIT_USER_EMAIL": "admin@aiagenthub.example",
            # 대문자, 소문자, 숫자, 기호가 모두 있어야 로그인 비밀번호로 받아 준다.
            "LANGFUSE_INIT_USER_PASSWORD": f"Lf-1{secrets.token_hex(16)}",
        },
        "otlp.env": {
            "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": TRACES_ENDPOINT,
            # OpenTelemetry는 이 변수의 값을 URL 인코딩된 것으로 읽는다.
            "OTEL_EXPORTER_OTLP_TRACES_HEADERS": "Authorization=" + quote(f"Basic {basic}", ""),
        },
    }


def write_secrets(target: Path) -> bool:
    """새로 만들었으면 True, 이미 있으면 False. 중간에 끊겨도 반쪽만 남지 않는다."""
    if target.exists():
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    # mkdtemp는 소유자만 들어갈 수 있는 디렉터리를 만든다.
    staging = Path(tempfile.mkdtemp(prefix=f"{target.name}.", dir=target.parent))
    try:
        for name, values in build_files().items():
            path = staging / name
            path.touch(mode=0o600)
            path.write_text("".join(f"{k}={v}\n" for k, v in values.items()), encoding="utf-8")
        staging.rename(target)
    except BaseException:
        for path in staging.glob("*"):
            path.unlink()
        staging.rmdir()
        raise
    return True


def main() -> None:
    target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else DEFAULT_DIR
    if write_secrets(target):
        print(f"만들었다: {target}")
    else:
        print(f"이미 있어서 그대로 둔다: {target}")


if __name__ == "__main__":
    main()
