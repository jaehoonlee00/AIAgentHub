"""시험이 함께 쓰는 것. 저장소의 패키지를 임시 디렉터리에 옮겨 고쳐 본다."""

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
PACKAGES_DIR = ROOT / "packages/context"
TOOLS_DIR = ROOT / "contracts/tools"
_SOURCE = yaml.safe_load((PACKAGES_DIR / "finance-budget/package.yaml").read_text(encoding="utf-8"))

type Write = Callable[..., Path]


@pytest.fixture
def doc() -> dict[str, Any]:
    """저장소의 패키지 finance-budget을 읽은 값. 시험마다 새 사본이다."""
    return copy.deepcopy(_SOURCE)


@pytest.fixture
def write(tmp_path: Path) -> Write:
    """값을 <임시 디렉터리>/packages/<이름>/package.yaml로 쓰고 packages 디렉터리를 돌려준다."""

    def _write(value: Any, name: str | None = None, text: str | None = None) -> Path:
        root = tmp_path / "packages"
        directory = root / (name or value["id"])
        directory.mkdir(parents=True, exist_ok=True)
        body = (
            text if text is not None else yaml.safe_dump(value, allow_unicode=True, sort_keys=False)
        )
        (directory / "package.yaml").write_text(body, encoding="utf-8")
        return root

    return _write
