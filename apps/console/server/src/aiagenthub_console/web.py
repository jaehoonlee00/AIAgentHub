"""화면의 파일. 뜰 때 모두 읽어 두고 그 목록에서만 준다. 요청의 경로로 파일을 찾지 않는다."""

import re
from dataclasses import dataclass
from pathlib import Path

ASSET_NAME = re.compile(r"[A-Za-z0-9._-]{1,200}", re.ASCII)
# 컴퓨터마다 다른 mimetypes에 기대지 않는다. nosniff라 형식이 틀리면 스크립트가 돌지 않는다.
_TYPES = {
    ".css": "text/css; charset=utf-8",
    ".ico": "image/x-icon",
    ".jpg": "image/jpeg",
    ".js": "text/javascript; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".txt": "text/plain; charset=utf-8",  # 실려 나가는 꾸러미의 고지문
    ".webp": "image/webp",
    ".woff2": "font/woff2",
}


class WebError(Exception):
    """화면의 빌드가 없거나 계약의 꼴이 아니다."""


@dataclass(frozen=True)
class Web:
    index: bytes
    assets: dict[str, tuple[bytes, str]]  # 이름 -> (내용, 형식)

    @staticmethod
    def read(directory: str) -> "Web":
        root = Path(directory)
        assets = {}
        try:
            index = (root / "index.html").read_bytes()
            for path in (root / "assets").iterdir():
                if not ASSET_NAME.fullmatch(path.name):
                    raise WebError
                kind = _TYPES.get(path.suffix, "application/octet-stream")
                assets[path.name] = (path.read_bytes(), kind)
        except (OSError, ValueError):
            raise WebError from None
        return Web(index, assets)
