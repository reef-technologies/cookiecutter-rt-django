from os import environ
from pathlib import Path

DATABASE_URL = environ["DATABASE_URL"]
LOCAL_BACKUP_PATH = Path(dir_) if (dir_ := environ.get("BACKUP_LOCAL_DIR")) else None
LOCAL_ROTATE_KEEP_LAST = (keep_last := environ.get("BACKUP_LOCAL_ROTATE_KEEP_LAST")) and int(keep_last)

B2_BUCKET = environ["B2_BUCKET"]
B2_FOLDER = environ["B2_FOLDER"]
B2_APPLICATION_KEY_ID = environ["B2_APPLICATION_KEY_ID"]
B2_APPLICATION_KEY = environ["B2_APPLICATION_KEY"]

if environ.get("SENTRY_DSN"):
    import sentry_sdk

    sentry_sdk.init()
