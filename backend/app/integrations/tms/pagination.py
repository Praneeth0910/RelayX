"""Safe traversal helpers for the provider's next_page NDR contract."""

from __future__ import annotations

from collections.abc import Callable, Iterator

from app.integrations.tms.errors import TmsPaginationError
from app.integrations.tms.schemas import TmsNdrRecord


def iter_ndr_records(
    fetch_page: Callable[..., object],
    *,
    status: str = "open",
    per_page: int = 50,
    max_pages: int = 1000,
) -> Iterator[TmsNdrRecord]:
    """Yield NDRs following next_page; fail closed on cycles or unbounded feeds."""

    if status not in {"open", "closed"}:
        raise ValueError("status must be 'open' or 'closed'")
    if per_page < 1 or per_page > 500:
        raise ValueError("per_page must be between 1 and 500")
    if max_pages < 1:
        raise ValueError("max_pages must be positive")

    current_page = 1
    visited: set[int] = set()

    for _ in range(max_pages):
        if current_page in visited:
            raise TmsPaginationError("TMS pagination repeated a page")
        visited.add(current_page)
        result = fetch_page(status=status, page=current_page, per_page=per_page)
        data = getattr(result, "data", None)
        next_page = getattr(result, "next_page", None)
        response_page = getattr(result, "page", None)

        if not isinstance(data, list) or response_page != current_page:
            raise TmsPaginationError("TMS pagination response did not match the requested page")
        yield from data

        if next_page is None:
            return
        if not isinstance(next_page, int) or next_page <= current_page or next_page in visited:
            raise TmsPaginationError("TMS returned an invalid next_page value")
        current_page = next_page

    raise TmsPaginationError("TMS pagination exceeded the configured page limit")
