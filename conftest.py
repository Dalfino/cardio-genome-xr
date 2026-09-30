"""Root conftest: make cgen-core importable without installation (CI parity)."""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
CORE = REPO_ROOT / "packages" / "cgen-core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))
