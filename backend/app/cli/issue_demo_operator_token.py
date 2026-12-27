"""Issue a 15-minute operator token for the isolated local judge demo."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.operator_auth import issue_demo_operator_token


def main() -> None:
    settings = get_settings()
    token = issue_demo_operator_token(settings, lifetime_seconds=900)
    print("Local demo operator token (expires in 15 minutes; keep it out of source control):")
    print(token)
    print("Paste this into Operations -> Connect session. It is held in browser memory only.")


if __name__ == "__main__":
    main()
