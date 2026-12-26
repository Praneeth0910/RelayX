"""CLI dispatcher for explicit worker supervisor operations."""

import app.workers.runtime


if __name__ == "__main__":
    raise SystemExit(app.workers.runtime.main())
