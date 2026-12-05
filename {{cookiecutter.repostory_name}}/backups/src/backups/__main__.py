import json
import subprocess
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from time import sleep

import click
import structlog
from prometheus_client import start_http_server
from tabulate import tabulate

from .managers import B2BackupManager, LocalBackupManager
from .metrics import update_metrics
from .settings import (
    B2_APPLICATION_KEY,
    B2_APPLICATION_KEY_ID,
    B2_BUCKET,
    DATABASE_URL,
    LOCAL_BACKUP_PATH,
    LOCAL_ROTATE_KEEP_LAST,
)

log = structlog.get_logger(__name__)

format_arg = click.option("--format", type=click.Choice(["json", "table"]), default="json", show_default=True)


@click.group()
def cli() -> None:
    """Manage database backups."""
    structlog.configure(logger_factory=structlog.PrintLoggerFactory(file=sys.stderr))


@cli.command()
def create() -> None:
    """Create a database backup."""

    if not LOCAL_BACKUP_PATH and not B2_BUCKET:
        raise click.ClickException("Set BACKUP_LOCAL_DIR or B2_BUCKET")

    dump_command = ["pg_dump", "-Fc", "--compress=zstd", "-c", "--if-exists", DATABASE_URL]
    filename = datetime.now().strftime("db_%Y-%m-%d_%H%M%S.Fc.dump.zstd")

    if LOCAL_BACKUP_PATH:
        LOCAL_BACKUP_PATH.mkdir(parents=True, exist_ok=True)
        local_backup_path = LOCAL_BACKUP_PATH / filename
        with local_backup_path.open("wb") as file:
            result = subprocess.run(dump_command, stdout=file)
            if result.returncode != 0:
                local_backup_path.unlink(missing_ok=True)
                raise SystemExit(result.returncode)
        log.info("Saved local backup", path=str(local_backup_path))
    else:
        local_backup_path = None

    if B2_BUCKET:
        b2_manager = B2BackupManager(
            application_key_id=B2_APPLICATION_KEY_ID,
            application_key=B2_APPLICATION_KEY,
            bucket_name=B2_BUCKET,
        )
        if local_backup_path:
            b2_manager.upload_backup(local_backup_path, filename)
        else:  # stream directly to B2
            dump_proc = subprocess.Popen(dump_command, stdout=subprocess.PIPE)

            if (stdout := dump_proc.stdout) is None:
                dump_proc.kill()
                raise click.ClickException("failed to open pg_dump stdout")

            class _DumpStream:
                def read(self, size: int = -1) -> bytes:
                    chunk = stdout.read(size)
                    if chunk:
                        return chunk
                    returncode = dump_proc.wait()
                    if returncode != 0:
                        raise subprocess.CalledProcessError(returncode, dump_proc.args)
                    return b""

            try:
                b2_manager.upload_backup_stream(_DumpStream(), filename)
            except subprocess.CalledProcessError as error:
                raise SystemExit(error.returncode) from error
            finally:
                stdout.close()
                if dump_proc.poll() is None:
                    dump_proc.kill()
                    dump_proc.wait()

    print(filename)


@cli.command(name="list")
@format_arg
def list_(format: str) -> None:
    """List available backups."""

    backups = []

    if LOCAL_BACKUP_PATH:
        local_manager = LocalBackupManager(LOCAL_BACKUP_PATH)
        backups.extend(local_manager.iter_backups())

    if B2_BUCKET:
        b2_manager = B2BackupManager(
            application_key_id=B2_APPLICATION_KEY_ID,
            application_key=B2_APPLICATION_KEY,
            bucket_name=B2_BUCKET,
        )
        backups.extend(list(b2_manager.iter_backups()))

    backups.sort(key=lambda backup: backup.created_at, reverse=True)

    result = [asdict(backup) for backup in backups]
    match format:
        case "json":
            json.dump(result, sys.stdout, indent=2, default=str)
        case "table":
            print(tabulate(result, headers="keys", tablefmt="grid"))
        case _:
            raise click.ClickException(f"invalid format: {format}")


@cli.command()
def rotate() -> None:
    """Remove local backups beyond the retention count."""

    if not LOCAL_ROTATE_KEEP_LAST or not LOCAL_BACKUP_PATH:
        return

    log.info("Rotating backup files", keep_last=LOCAL_ROTATE_KEEP_LAST)
    local_manager = LocalBackupManager(LOCAL_BACKUP_PATH)
    backups = sorted(
        local_manager.iter_backups(),
        key=lambda backup: backup.created_at,
        reverse=True,
    )

    to_remove = backups[LOCAL_ROTATE_KEEP_LAST:]
    for backup in to_remove:
        backup.location.unlink()
    log.info("Removed", files=[str(backup.location) for backup in to_remove])


@cli.command()
@click.argument("source")
def restore(source: str) -> None:
    """Restore the database from a local path or B2 URI."""
    restore_command = ["pg_restore", "--clean", "--if-exists", "--dbname", DATABASE_URL]

    if source.startswith(("b2://", "b2id://")):
        b2_manager = B2BackupManager(
            bucket_name=B2_BUCKET or "",
            application_key_id=B2_APPLICATION_KEY_ID,
            application_key=B2_APPLICATION_KEY,
        )
        with subprocess.Popen(restore_command, stdin=subprocess.PIPE) as restore_proc:
            if restore_proc.stdin is None:
                raise click.ClickException("failed to open pg_restore stdin")
            try:
                b2_manager.download_backup(source).save(restore_proc.stdin, allow_seeking=restore_proc.stdin.seekable())
            except ValueError as error:
                raise click.ClickException(str(error)) from error
            except BrokenPipeError:
                pass
        if restore_proc.returncode:
            raise SystemExit(restore_proc.returncode)
        return

    with Path(source).open("rb") as dump:
        result = subprocess.run(restore_command, stdin=dump)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


@cli.command(name="serve-metrics")
@click.option("--port", type=int, default=8000, show_default=True)
@click.option("--interval", type=click.IntRange(min=1), default=600, show_default=True, help="Refresh interval (s)")
def serve_metrics(port: int, interval: int) -> None:
    """Expose Prometheus metrics about backups."""

    log.info("Starting metrics server", port=port, interval=interval)
    start_http_server(port)
    while True:
        update_metrics()
        sleep(interval)


if __name__ == "__main__":
    cli()
