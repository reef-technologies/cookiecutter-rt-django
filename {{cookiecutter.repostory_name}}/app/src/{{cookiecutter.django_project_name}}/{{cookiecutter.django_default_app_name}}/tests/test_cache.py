import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from django.core.cache import cache


def test_default_cache_shares_values_across_processes():
    key = f"test:shared-cache:{uuid4()}"
    read_cache = "import sys\nfrom django.core.cache import cache\nassert cache.get(sys.argv[1]) == 'shared'\n"

    cache.set(key, "shared", timeout=60)
    try:
        subprocess.run(
            [sys.executable, "-c", read_cache, key],
            cwd=Path(__file__).resolve().parents[3],
            check=True,
            timeout=10,
        )
    finally:
        cache.delete(key)
