import json
import os
import subprocess
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from functools import cache, wraps
from shutil import copyfileobj
from typing import Literal

import boto3
import click
import sentry_sdk
from boto3.resources.base import ServiceResource
from botocore.exceptions import BotoCoreError, ClientError
from tabulate import tabulate

DB_BACKUPS_FOLDER = "db"
MANUAL = "manual"
BACKUP_TYPES = ("daily", "weekly", "monthly", MANUAL, "pre-deploy")
BACKUP_FOLDERS = tuple(f"{DB_BACKUPS_FOLDER}/{kind}" for kind in BACKUP_TYPES)
DUMP_SUFFIX = ".Fc.dump.zstd"
DUMP_PATTERN = "db_%Y-%m-%d_%H%M%S" + DUMP_SUFFIX
PART_SIZE = 32 * 1024 * 1024


@dataclass
class Backup:
    location: str
    created_at: datetime
    size_bytes: int


@cache
def get_s3():
    return boto3.resource(
        "s3",
        region_name=os.environ["AWS_DEFAULT_REGION"],
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
    )


def get_bucket() -> ServiceResource:
    return get_s3().Bucket(os.environ["S3_BUCKET"])


def create_backup(backup_type: str) -> str:
    bucket = get_bucket()
    created_at = datetime.now(UTC)
    key = f"{DB_BACKUPS_FOLDER}/{backup_type}/{created_at.strftime(DUMP_PATTERN)}"
    command = ["pg_dump", "-Fc", "--compress=zstd", "-c", "--if-exists", os.environ["DATABASE_URL"]]
    upload = bucket.Object(key).initiate_multipart_upload()
    parts = []
    try:
        with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
            try:
                if process.stdout is None:
                    raise RuntimeError("Missing pg_dump stdout")
                while chunk := process.stdout.read(PART_SIZE):
                    number = len(parts) + 1
                    result = upload.Part(number).upload(Body=chunk)
                    parts.append({"PartNumber": number, "ETag": result["ETag"]})
            except BaseException:
                process.kill()
                raise
            if status := process.wait():
                raise subprocess.CalledProcessError(status, command)
        if not parts:
            raise ValueError("pg_dump produced an empty backup")
        upload.complete(MultipartUpload={"Parts": parts})
    except BaseException:
        upload.abort()
        raise
    return key


def list_backups(output_format: Literal["json", "table"]) -> str:
    bucket = get_bucket()
    backups = [
        Backup(f"s3://{bucket.name}/{obj.key}", obj.last_modified, obj.size)
        for folder in (DB_BACKUPS_FOLDER, *BACKUP_FOLDERS)
        for obj in bucket.objects.filter(Prefix=f"{folder}/db_", Delimiter="/")
        if obj.key.endswith(DUMP_SUFFIX)
    ]
    backups.sort(key=lambda backup: backup.created_at, reverse=True)
    rows = [asdict(backup) for backup in backups]
    if output_format == "table":
        return tabulate(rows, headers="keys", tablefmt="grid")
    return json.dumps(rows, indent=2, default=str)


def restore_backup(source: str) -> None:
    command = ["pg_restore", "--single-transaction", "--clean", "--if-exists", "--dbname", os.environ["DATABASE_URL"]]
    if not source.startswith("s3://"):
        with open(source, "rb") as dump:
            subprocess.run(command, stdin=dump, check=True)
        return

    bucket = get_bucket()
    prefix = f"s3://{bucket.name}/"
    key = source.removeprefix(prefix)
    folder, _, filename = key.rpartition("/")
    if not source.startswith(prefix) or not filename or folder not in ("", DB_BACKUPS_FOLDER, *BACKUP_FOLDERS):
        raise ValueError(f"Expected {prefix}{DB_BACKUPS_FOLDER}/<type>/<filename>")
    with closing(bucket.Object(key).get()["Body"]) as body:
        with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
            if process.stdin is None:
                raise RuntimeError("Missing pg_restore stdin")
            copyfileobj(body, process.stdin)
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, command)


def handle_errors[**P](command: Callable[P, None]) -> Callable[P, None]:
    @wraps(command)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            command(*args, **kwargs)
        except subprocess.CalledProcessError as exc:
            sentry_sdk.capture_message(f"{exc.cmd[0]} exited with status {exc.returncode}", level="error")
            raise SystemExit(exc.returncode) from exc
        except (ValueError, OSError, BotoCoreError, ClientError) as exc:
            sentry_sdk.capture_exception(exc)
            raise click.ClickException(str(exc)) from exc

    return wrapper


@click.group()
def cli() -> None:
    """Manage PostgreSQL backups."""
    sentry_sdk.init(include_local_variables=False)


@cli.command()
@click.option("--type", "backup_type", type=click.Choice(BACKUP_TYPES), default=MANUAL, show_default=True)
@handle_errors
def create(backup_type: str) -> None:
    """Stream a database dump to S3."""
    click.echo(create_backup(backup_type))


@cli.command(name="list")
@click.option("--format", "output_format", type=click.Choice(["json", "table"]), default="json", show_default=True)
@handle_errors
def list_(output_format: Literal["json", "table"]) -> None:
    """List S3 backups, newest first."""
    click.echo(list_backups(output_format))


@cli.command()
@click.argument("source")
@handle_errors
def restore(source: str) -> None:
    """Restore from a local path or an s3://bucket/db/<type>/filename URL."""
    restore_backup(source)


if __name__ == "__main__":
    cli()
