from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
from pathlib import Path
import signal
import sys
import threading

from fault_proxy.config import DEFAULT_UPSTREAM_BASE_URL, ProxyConfig
from fault_proxy.proxy import create_proxy_server


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fault_proxy",
        description="Localhost-only fault-injection HTTP proxy for RelayX TMS validation",
    )
    parser.add_argument("--listen-host", default="127.0.0.1")
    parser.add_argument("--listen-port", type=int, default=18080)
    parser.add_argument("--upstream-base-url", default=DEFAULT_UPSTREAM_BASE_URL)
    parser.add_argument(
        "--allowed-upstream-host",
        action="append",
        dest="allowed_upstream_hosts",
        default=None,
        help="Allowed upstream hostname (can be repeated; defaults to sandbox host)",
    )
    parser.add_argument(
        "--allow-local-mock-upstream",
        action="store_true",
        help="Allow loopback mock HTTP/HTTPS upstream for local unit tests only",
    )
    parser.add_argument(
        "--fault-mode",
        choices=("none", "drop_after_response"),
        default="none",
    )
    parser.add_argument(
        "--post-response-fault-style",
        choices=("close_before_status", "partial_headers_then_drop"),
        default="close_before_status",
    )
    parser.add_argument("--connect-timeout-sec", type=float, default=10.0)
    parser.add_argument("--read-timeout-sec", type=float, default=20.0)
    parser.add_argument("--proof-dir", default="experiments/evidence/raw/proxy-proofs")
    parser.add_argument("--log-file", default="experiments/local/fault-proxy.log")
    return parser


def parse_config(argv: Sequence[str] | None = None) -> ProxyConfig:
    args = build_arg_parser().parse_args(list(argv) if argv is not None else None)
    log_file = Path(args.log_file) if args.log_file else None
    kwargs: dict[str, object] = {
        "listen_host": args.listen_host,
        "listen_port": args.listen_port,
        "upstream_base_url": args.upstream_base_url,
        "allow_local_mock_upstream": args.allow_local_mock_upstream,
        "fault_mode": args.fault_mode,
        "post_response_fault_style": args.post_response_fault_style,
        "connect_timeout_sec": args.connect_timeout_sec,
        "read_timeout_sec": args.read_timeout_sec,
        "proof_dir": Path(args.proof_dir),
        "log_file": log_file,
    }
    if args.allowed_upstream_hosts:
        kwargs["allowed_upstream_hosts"] = frozenset(args.allowed_upstream_hosts)
    return ProxyConfig(**kwargs)  # type: ignore[arg-type]


def main(argv: Sequence[str] | None = None) -> int:
    try:
        config = parse_config(argv)
    except ValueError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    server = create_proxy_server(config)
    stop_event = threading.Event()

    def _handle_signal(_signum: int, _frame: object) -> None:
        stop_event.set()

    for sig_name in ("SIGINT", "SIGTERM"):
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            try:
                signal.signal(sig, _handle_signal)
            except (OSError, ValueError):
                pass

    try:
        server.start()
        if not server.wait_ready(timeout=5.0):
            print("Proxy server failed to start in time", file=sys.stderr)
            return 1
        ready_banner = {
            "event": "proxy_ready",
            "listen_host": config.listen_host,
            "listen_port": server.server_port,
            "base_url": server.base_url,
            "upstream_host": config.upstream_host,
            "fault_mode": config.fault_mode,
            "post_response_fault_style": config.post_response_fault_style,
            "proof_dir": str(config.proof_dir),
        }
        print(json.dumps(ready_banner, sort_keys=True), flush=True)
        while not stop_event.is_set():
            stop_event.wait(timeout=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
