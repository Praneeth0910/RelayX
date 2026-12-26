"""CLI dispatcher for explicit worker supervisor operations."""

from app.workers.runtime import main


if __name__ == "__main__":
    raise SystemExit(main())
