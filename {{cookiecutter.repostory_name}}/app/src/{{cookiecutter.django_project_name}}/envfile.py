"""Load the repository's .env file into os.environ.

settings.py and otel.py both read the environment when they are imported, and wsgi.py, asgi.py and
celery.py import otel.py before settings.py, so both modules call this first. Nothing is loaded when
the environment is already provided, e.g. by Docker Compose's env_file.
"""

import environ

# app/src, the same base settings.py uses: this file's directory, then its parent
root = environ.Path(__file__) - 2


def load_env_file() -> None:
    env = environ.Env()
    if env("ENV", default=None) is None:
        # the repository root's .env; variables already set in os.environ are kept
        env.read_env(root("../../.env"))
