"""Root conftest: make cgen-core importable without installation (CI parity).

Security note (A5.4/A5.5): production defaults are fail-closed
(CGX_AUTH_MODE=required + CGX_RATE_LIMIT=120/60). The hermetic test suite
explicitly opts out of both via env defaults below and instead exercises the
real mechanisms in packages/cgen-core/tests/test_auth.py and
test_ratelimit.py — the opt-out is the documented escape hatch, not a
backdoor.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("CGX_AUTH_MODE", "off")
os.environ.setdefault("CGX_RATE_LIMIT", "off")

REPO_ROOT = Path(__file__).resolve().parent
CORE = REPO_ROOT / "packages" / "cgen-core"
if str(CORE) not in sys.path:
    sys.path.insert(0, str(CORE))
