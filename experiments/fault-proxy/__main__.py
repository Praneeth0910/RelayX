from __future__ import annotations

from pathlib import Path
import sys

_PACKAGE_ROOT = str(Path(__file__).resolve().parent)
if _PACKAGE_ROOT not in sys.path:
    sys.path.insert(0, _PACKAGE_ROOT)

from fault_proxy.__main__ import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
