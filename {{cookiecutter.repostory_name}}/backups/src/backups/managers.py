import re
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import BinaryIO

import structlog
from b2sdk.v2 import B2Api, DownloadedFile, InMemoryAccountInfo
from structlog.contextvars import bound_contextvars

from .settings import B2_BUCKET, B2_FOLDER

log = structlog.getLogger(__name__)


def check_pg_restore(backup_path: Path, expected_record: str = " TABLE DATA public django_migrations ") -> bool:
    """Check whether the backup ToC can be read, and whether it contains specific record."""

    with bound_contextvars(backup_path=backup_path):
        log.debug("Testing readability of the backup")
        result = subprocess.run(["pg_restore", "-l", str(backup_path)], capture_output=True)
        if result.returncode != 0:
            log.error("Backup is not a valid PostgreSQL dump", result=result)
            return False

        with bound_contextvars(expected_record=expected_record):
            log.debug("Checking if backup contains expected record")
            if expected_record not in result.stdout.decode():
                log.error("Backup is missing expected record", result=result)
                return False

            return True


def cached_method(method: Callable) -> Callable:
    @wraps(method)
    def wrapper(self, *args, **kwargs):
        cache_key = (*args, *sorted(kwargs.items()))

        if not hasattr(self, "_cache"):
            self._cache = {}

        try:
            return self._cache[cache_key]
        except KeyError:
            self._cache[cache_key] = result = method(self, *args, **kwargs)
            return result

    return wrapper


@dataclass
class Backup:
    location: Path
    created_at: datetime
    size_bytes: int

    def __hash__(self) -> int:
        return hash(self.location)


class BackupManager:
    def iter_backups(self) -> Iterator[Backup]:
        raise NotImplementedError

    def check_is_operational(self, backup: Backup) -> bool:
        raise NotImplementedError


@dataclass
class LocalBackupManager(BackupManager):
    backups_path: Path
    extension: str = "zstd"

    def iter_backups(self) -> Iterator[Backup]:
        for backup_path in sorted(self.backups_path.glob(f"*.{self.extension}")):
            stat = backup_path.stat()
            yield Backup(
                location=backup_path,
                created_at=datetime.fromtimestamp(stat.st_ctime, tz=UTC),
                size_bytes=stat.st_size,
            )

    @cached_method
    def check_is_operational(self, backup: Backup) -> bool:
        return check_pg_restore(backup.location)


@dataclass
class B2BackupManager(BackupManager):
    bucket_name: str
    application_key_id: str
    application_key: str

    b2: B2Api = field(default_factory=lambda: B2Api(InMemoryAccountInfo()))
    integrity_check_download_bytes: int = 1024 * 1024 * 10

    def __post_init__(self):
        log.debug("Authorizing B2 account")
        self.b2.authorize_account("production", self.application_key_id, self.application_key)

    def download_backup(self, source: str) -> DownloadedFile:
        if match := re.match(r"b2id://([^/]+)", source):
            file_id = match.group(1)
            return self.b2.download_file_by_id(file_id)

        if match := re.match(r"b2://([^/]+)/(.+)", source):
            bucket_name, file_name = match.groups()
            return self.b2.get_bucket_by_name(bucket_name).download_file_by_name(file_name)

        raise ValueError(f"Invalid B2 URI: {source}")

    def upload_backup(self, source: Path, file_name: str) -> None:
        remote_name = f"{B2_FOLDER}/{file_name}" if B2_FOLDER else file_name
        log.info("Uploading backup", bucket=self.bucket_name, file_name=remote_name)
        bucket = self.b2.get_bucket_by_name(self.bucket_name)
        bucket.upload_local_file(local_file=str(source), file_name=remote_name)

    def upload_backup_stream(self, source: BinaryIO, file_name: str) -> None:
        remote_name = f"{B2_FOLDER}/{file_name}" if B2_FOLDER else file_name
        log.info("Uploading backup", bucket=self.bucket_name, file_name=remote_name)
        bucket = self.b2.get_bucket_by_name(self.bucket_name)
        bucket.upload_unbound_stream(source, remote_name)

    def iter_backups(self) -> Iterator[Backup]:
        bucket = self.b2.get_bucket_by_name(B2_BUCKET)
        for file_version, _ in bucket.ls(B2_FOLDER):
            yield Backup(
                location=Path(file_version.file_name),
                created_at=datetime.fromtimestamp(file_version.upload_timestamp / 1000, tz=UTC),
                size_bytes=file_version.size,
            )

    @cached_method
    def check_is_operational(self, backup: Backup) -> bool:
        """
        Download only head of the backup file, and use it to retrieve DB ToC.
        N.B.: If it fails, switch to streaming: curl -s <URL_TO_BACKUP> | pg_restore -l
        """

        log.debug("Downloading a part of the backup for integrity check", backup=backup)
        bucket = self.b2.get_bucket_by_name(self.bucket_name)
        downloaded_file = bucket.download_file_by_name(
            str(backup.location), range_=(0, self.integrity_check_download_bytes)
        )
        with NamedTemporaryFile() as temp_file:
            downloaded_file.save(temp_file)
            return check_pg_restore(temp_file.name)
