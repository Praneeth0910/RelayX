from __future__ import annotations

from dataclasses import dataclass, field
import math
from pathlib import Path
from urllib.parse import urlsplit

LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
DEFAULT_UPSTREAM_BASE_URL: str = "https://d2fx6o52qv8n2b.cloudfront.net"
DEFAULT_ALLOWED_UPSTREAM_HOSTS: frozenset[str] = frozenset({"d2fx6o52qv8n2b.cloudfront.net"})
VALID_FAULT_MODES: frozenset[str] = frozenset({"none", "drop_after_response"})
VALID_POST_RESPONSE_FAULT_STYLES: frozenset[str] = frozenset(
    {"close_before_status", "partial_headers_then_drop"}
)
MAX_CONNECT_TIMEOUT_SEC: float = 30.0
MAX_READ_TIMEOUT_SEC: float = 60.0


def _validate_positive_bounded_timeout(name: str, value: float, upper_bound: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number, got {type(value).__name__}")
    numeric = float(value)
    if not math.isfinite(numeric) or numeric <= 0.0 or numeric > upper_bound:
        raise ValueError(f"{name} must satisfy 0 < {name} <= {upper_bound}, got {value!r}")
    return numeric


@dataclass
class ProxyConfig:
    listen_host: str = "127.0.0.1"
    listen_port: int = 18080
    upstream_base_url: str = DEFAULT_UPSTREAM_BASE_URL
    allowed_upstream_hosts: frozenset[str] = field(
        default_factory=lambda: DEFAULT_ALLOWED_UPSTREAM_HOSTS
    )
    allow_local_mock_upstream: bool = False
    fault_mode: str = "none"
    post_response_fault_style: str = "close_before_status"
    connect_timeout_sec: float = 10.0
    read_timeout_sec: float = 20.0
    proof_dir: Path = Path("experiments/evidence/raw/proxy-proofs")
    log_file: Path | None = Path("experiments/local/fault-proxy.log")

    def __post_init__(self) -> None:
        if not isinstance(self.listen_host, str) or self.listen_host not in LOOPBACK_HOSTS:
            raise ValueError(
                f"listen_host must be one of {sorted(LOOPBACK_HOSTS)}, got {self.listen_host!r}"
            )

        if isinstance(self.listen_port, bool) or not isinstance(self.listen_port, int):
            raise ValueError(f"listen_port must be an int, got {self.listen_port!r}")
        if self.listen_port < 0 or self.listen_port > 65535:
            raise ValueError(f"listen_port must be between 0 and 65535, got {self.listen_port!r}")

        if not isinstance(self.allow_local_mock_upstream, bool):
            raise ValueError("allow_local_mock_upstream must be a bool")

        if isinstance(self.allowed_upstream_hosts, str):
            normalized_hosts = frozenset({self.allowed_upstream_hosts.strip().lower()})
        else:
            normalized_hosts = frozenset(
                str(host).strip().lower() for host in self.allowed_upstream_hosts if str(host).strip()
            )
        if not normalized_hosts:
            raise ValueError("allowed_upstream_hosts must not be empty")
        self.allowed_upstream_hosts = normalized_hosts

        if not isinstance(self.upstream_base_url, str) or not self.upstream_base_url.strip():
            raise ValueError("upstream_base_url must be a non-empty URL string")
        parsed = urlsplit(self.upstream_base_url.strip())
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("upstream_base_url must not contain embedded credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("upstream_base_url must not contain query parameters or fragments")

        scheme = parsed.scheme.lower()
        hostname = (parsed.hostname or "").lower()
        if not hostname:
            raise ValueError(f"upstream_base_url must include a hostname: {self.upstream_base_url!r}")

        try:
            _ = parsed.port
        except ValueError as exc:
            raise ValueError(f"upstream_base_url has an invalid port: {self.upstream_base_url!r}") from exc

        is_local_mock = self.allow_local_mock_upstream and hostname in LOOPBACK_HOSTS
        if is_local_mock:
            if scheme not in {"http", "https"}:
                raise ValueError(
                    f"local mock upstream scheme must be http or https, got {scheme!r}"
                )
        else:
            if scheme != "https":
                raise ValueError(
                    f"upstream_base_url scheme must be 'https', got {scheme!r}"
                )
            if hostname not in self.allowed_upstream_hosts:
                raise ValueError(
                    f"upstream host {hostname!r} is not in allowed_upstream_hosts "
                    f"{sorted(self.allowed_upstream_hosts)}"
                )

        if self.fault_mode not in VALID_FAULT_MODES:
            raise ValueError(
                f"fault_mode must be one of {sorted(VALID_FAULT_MODES)}, got {self.fault_mode!r}"
            )

        if self.post_response_fault_style not in VALID_POST_RESPONSE_FAULT_STYLES:
            raise ValueError(
                f"post_response_fault_style must be one of "
                f"{sorted(VALID_POST_RESPONSE_FAULT_STYLES)}, got {self.post_response_fault_style!r}"
            )

        self.connect_timeout_sec = _validate_positive_bounded_timeout(
            "connect_timeout_sec", self.connect_timeout_sec, MAX_CONNECT_TIMEOUT_SEC
        )
        self.read_timeout_sec = _validate_positive_bounded_timeout(
            "read_timeout_sec", self.read_timeout_sec, MAX_READ_TIMEOUT_SEC
        )

        self.proof_dir = Path(self.proof_dir)
        if self.log_file is not None:
            self.log_file = Path(self.log_file)

    @property
    def upstream_scheme(self) -> str:
        return urlsplit(self.upstream_base_url.strip()).scheme.lower()

    @property
    def upstream_host(self) -> str:
        return (urlsplit(self.upstream_base_url.strip()).hostname or "").lower()

    @property
    def upstream_port(self) -> int:
        parsed = urlsplit(self.upstream_base_url.strip())
        if parsed.port is not None:
            return parsed.port
        return 443 if parsed.scheme.lower() == "https" else 80

    @property
    def upstream_netloc(self) -> str:
        parsed = urlsplit(self.upstream_base_url.strip())
        return parsed.netloc

    @property
    def upstream_base_path(self) -> str:
        return urlsplit(self.upstream_base_url.strip()).path.rstrip("/")
