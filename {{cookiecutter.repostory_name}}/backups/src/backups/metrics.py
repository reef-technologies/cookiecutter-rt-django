import structlog
from prometheus_client import Gauge, Histogram

from .managers import B2BackupManager, LocalBackupManager
from .settings import B2_APPLICATION_KEY, B2_APPLICATION_KEY_ID, B2_BUCKET, LOCAL_BACKUP_PATH

log = structlog.get_logger(__name__)

MiB = 1
GiB = 1024 * MiB

backup_size = Histogram(
    "backup_size",
    "Size of the backup",
    unit="MiB",
    buckets=(
        16 * MiB,
        64 * MiB,
        256 * MiB,
        1 * GiB,
        2 * GiB,
        4 * GiB,
        8 * GiB,
        16 * GiB,
        32 * GiB,
        64 * GiB,
        128 * GiB,
        256 * GiB,
        512 * GiB,
        1024 * GiB,
    ),
)
total_backup_size = Gauge("total_backup_size", "Total size of all backups", unit="MiB")
backup_count = Gauge("backup_count", "Number of backups")
first_backup_time = Gauge("first_backup_time", "Timestamp of the first backup")
last_backup_time = Gauge("last_backup_time", "Timestamp of the last backup")
last_backup_is_operational = Gauge("last_backup_is_operational", "Last backup is checked")


def update_metrics() -> None:
    if B2_BUCKET:
        log.debug("Using B2 backup manager")
        manager = B2BackupManager(
            application_key_id=B2_APPLICATION_KEY_ID,
            application_key=B2_APPLICATION_KEY,
            bucket_name=B2_BUCKET,
        )
    elif LOCAL_BACKUP_PATH is not None:
        log.debug("Using local backup manager")
        manager = LocalBackupManager(LOCAL_BACKUP_PATH)
    else:
        log.debug("No backup destination configured")
        return

    backups = manager.iter_backups()
    first_backup, last_backup = None, None
    num_backups = 0
    total_size = 0
    for num_backups, backup in enumerate(backups, start=1):  # noqa: B007
        log.debug("Processing backup", backup=backup)
        size_mib = backup.size_bytes / 1024 / 1024
        backup_size.observe(size_mib)
        total_size += size_mib

        if not first_backup or first_backup.created_at > backup.created_at:
            first_backup = backup

        if not last_backup or last_backup.created_at < backup.created_at:
            last_backup = backup

    backup_count.set(num_backups)
    total_backup_size.set(total_size)

    if first_backup:
        first_backup_time.set(first_backup.created_at.timestamp())

    if last_backup:
        last_backup_time.set(last_backup.created_at.timestamp())
        log.debug("Checking newest backup", last_backup=last_backup)
        is_operational = manager.check_is_operational(last_backup)
        last_backup_is_operational.set(is_operational)
    else:
        log.debug("No backups found")
