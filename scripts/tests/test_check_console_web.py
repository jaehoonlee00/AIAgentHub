"""화면의 꾸러미와 만든 파일의 검사가 틀린 것을 잡는지 본다."""

import importlib.util
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps/console/web"
_spec = importlib.util.spec_from_file_location("web", ROOT / "scripts/check_console_web.py")
assert _spec and _spec.loader
web = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(web)


def lock(**changed: Any) -> dict[str, Any]:
    entry = {
        "version": "1.0.0",
        "license": "MIT",
        "resolved": "https://registry.npmjs.org/a/-/a-1.0.0.tgz",
        "integrity": "sha512-x",
    } | changed
    packages = {"": {"name": "web"}, "node_modules/b/node_modules/@s/a": entry}
    return {"lockfileVersion": 3, "packages": packages}


def test_allowed_licenses_are_the_ones_in_the_policy() -> None:
    policy = (ROOT / "docs/02-decision-policy.md").read_text("utf-8")
    (listed,) = re.findall(r"허용 목록은 (.*?)이다\.", policy)
    names = set(re.sub(r"\([^)]*\)", "", listed).replace(" ", "").split(","))
    assert names - {"BSD"} == web.ALLOWED - web.BSD
    assert "BSD" in names


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("MIT", True),
        ("MIT OR GPL-3.0-only", True),
        ("(GPL-3.0-only OR MIT) AND ISC", True),
        ("(MIT AND (Zlib OR ISC))", True),
        ("MIT AND GPL-3.0-only", False),
        ("GPL-3.0-only AND MIT OR AGPL-3.0-only", False),
        ("Apache-2.0 WITH LLVM-exception", False),
        ("UNLICENSED", False),
        ("SEE LICENSE IN LICENSE", False),
        ("LGPL-3.0", False),
        ("MIT OR", False),
        ("MIT OR OR ISC", False),
        ("MIT AND", False),
        ("MIT ISC", False),
        ("(MIT", False),
        ("MIT)", False),
        ("", False),
    ],
)
def test_license_expressions(expression: str, expected: bool) -> None:
    assert web.allowed(expression) is expected


def test_the_lock_file_passes() -> None:
    assert web.package_problems(json.loads((WEB / "package-lock.json").read_text("utf-8"))) == []
    assert web.package_problems(lock()) == []


@pytest.mark.parametrize(
    "changed",
    [
        {"license": "AGPL-3.0-only"},
        {"license": None},
        {"license": {"type": "MIT"}},
        {"resolved": "https://example.com/a.tgz"},
        {"resolved": "git+ssh://git@github.com/a/a.git#0"},
        {"integrity": None},
    ],
)
def test_a_wrong_package_is_found(changed: dict[str, Any]) -> None:
    (found,) = web.package_problems(lock(**changed))
    assert found.startswith("@s/a@1.0.0: ")


def test_an_unknown_lock_file_is_not_taken_as_fine() -> None:
    assert web.package_problems({"lockfileVersion": 1, "dependencies": {}})
    assert web.package_problems({"lockfileVersion": 3, "packages": {"": {}}})


INDEX = '<html><script type="module" src="/assets/index-abcd_-12.js"></script><p>글</p></html>'


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text(INDEX, "utf-8")
    (tmp_path / "assets/index-abcd_-12.js").write_text("1", "utf-8")
    (tmp_path / "assets/index-abcd1234.css").write_text("a{}", "utf-8")
    return tmp_path


def test_a_second_lock_file_is_refused(tmp_path: Path) -> None:
    """npm ci는 npm-shrinkwrap.json이 있으면 검사한 package-lock.json 대신 그것을 쓴다."""
    path = tmp_path / "package-lock.json"
    path.write_text(json.dumps(lock()), "utf-8")
    assert web.main(["packages", str(path)]) == 0
    (tmp_path / "npm-shrinkwrap.json").write_text("{}", "utf-8")
    assert web.main(["packages", str(path)]) == 1


def test_a_right_build_passes(dist: Path) -> None:
    assert web.build_problems(dist) == []


@pytest.mark.parametrize(
    ("file", "text"),
    [
        ("favicon.ico", ""),
        ("assets/deep/a-abcd1234.js", ""),
        ("assets/plain.js", ""),
        ("assets/가-abcd1234.js", ""),
        ("assets/a-abcd1234.css", "a{background:url(data:image/png;base64,x)}"),
        ("assets/a-abcd1234.css", '@import url("https://example.com/a.css");'),
        ("assets/a-abcd1234.css", '@import "https://example.com/a.css";'),
        ("index.html", INDEX + "<script>1</script>"),
        ("index.html", INDEX + "<style>a{}</style>"),
        ("index.html", INDEX + '<p style="color:red">글</p>'),
        ("index.html", INDEX + '<p onclick="a()">글</p>'),
        ("index.html", INDEX + '<link rel="icon" href="https://example.com/a.png">'),
        ("index.html", INDEX + '<script src="/assets/gone-abcd1234.js"></script>'),
        ("index.html", "<html></html>"),
    ],
)
def test_a_wrong_build_is_found(dist: Path, file: str, text: str) -> None:
    (dist / file).parent.mkdir(exist_ok=True)
    (dist / file).write_text(text, "utf-8")
    assert len(web.build_problems(dist)) == 1


def test_an_empty_build_is_found(tmp_path: Path) -> None:
    assert web.build_problems(tmp_path)


@pytest.mark.parametrize(
    ("node", "expected"), [(None, "node이(가) 없다"), ("v20.19.0", "있는 것은 v20.19.0")]
)
def test_missing_or_other_node_fails(tmp_path: Path, node: str | None, expected: str) -> None:
    """건너뛰지 않고 무엇이 없는지 말한다."""
    for command in ("bash", "cut", "dirname"):
        found = shutil.which(command)
        assert found
        (tmp_path / command).symlink_to(found)
    if node:
        for name in ("node", "npm"):
            (tmp_path / name).write_text(f"#!{tmp_path}/bash\necho {node}\n", "utf-8")
            (tmp_path / name).chmod(0o755)
    ran = subprocess.run(
        [str(tmp_path / "bash"), str(ROOT / "scripts/check-console-web.sh")],
        env=os.environ | {"PATH": str(tmp_path)},
        capture_output=True,
        text=True,
    )
    assert ran.returncode == 1
    assert expected in ran.stderr
