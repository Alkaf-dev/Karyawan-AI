from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from app.core.config import settings
from app.core.errors import IntegrationNotConfiguredError


class LocalStorage:
    def __init__(self) -> None:
        self.root = settings.media_dir

    def save_bytes(self, data: bytes, filename: str, subdir: str = "") -> tuple[str, Path]:
        safe_name = f"{uuid.uuid4().hex[:10]}-{Path(filename).name}"
        folder = self.root / subdir if subdir else self.root
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / safe_name
        path.write_bytes(data)
        relative = path.relative_to(self.root).as_posix()
        return f"/media/{relative}", path

    def checksum(self, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()


class S3Storage:
    """Interface placeholder that fails honestly until configured and boto3 installed."""

    def __init__(self) -> None:
        raise IntegrationNotConfiguredError(
            "S3 storage backend is not available in this build. Use STORAGE_BACKEND=local "
            "or install/configure the S3 driver."
        )


def get_storage() -> LocalStorage:
    if settings.storage_backend == "s3":
        return S3Storage()  # type: ignore[return-value]
    return LocalStorage()
