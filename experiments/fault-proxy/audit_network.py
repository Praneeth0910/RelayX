from __future__ import annotations

import argparse
from collections.abc import Callable
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

PROXY_ROOT = Path(__file__).resolve().parent
REPOSITORY_EXPERIMENTS_ROOT = PROXY_ROOT.parent
sys.path.insert(0, str(PROXY_ROOT))

from fault_proxy.network_guard import OBSERVED_HOSTS, install_network_guard  # noqa: E402


def _joined_python_path(entries: list[Path], existing: str | None) -> str:
    paths = [str(path) for path in entries]
    if existing:
        paths.append(existing)
    return os.pathsep.join(paths)


def _verify_guard_blocks_non_loopback(child_env: dict[str, str]) -> bool:
    def assert_blocked(label: str, operation: Callable[[], object]) -> None:
        try:
            operation()
        except AssertionError as exc:
            if "Network audit blocked" not in str(exc):
                raise
        else:
            raise RuntimeError(f"Network audit guard did not block {label}")

    probes = [
        ("getaddrinfo", lambda: socket.getaddrinfo("relayx-audit-blocked.invalid", 443)),
        ("gethostbyname", lambda: socket.gethostbyname("relayx-audit-blocked.invalid")),
        ("gethostbyname_ex", lambda: socket.gethostbyname_ex("relayx-audit-blocked.invalid")),
        ("gethostbyaddr", lambda: socket.gethostbyaddr("203.0.113.1")),
        ("getnameinfo", lambda: socket.getnameinfo(("203.0.113.1", 443), 0)),
        ("reverse loopback lookup", lambda: socket.getnameinfo(("127.0.0.1", 443), 0)),
        ("connect", lambda: socket.socket().connect(("203.0.113.1", 9))),
        ("connect_ex", lambda: socket.socket().connect_ex(("203.0.113.1", 9))),
        (
            "sendto",
            lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
                b"audit", ("203.0.113.1", 9)
            ),
        ),
    ]
    sendmsg_method = getattr(socket.socket, "sendmsg", None)
    if callable(sendmsg_method):
        def parent_sendmsg_probe() -> None:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.sendmsg([b"audit"], [], 0, ("203.0.113.1", 9))
            finally:
                sock.close()

        probes.append(("sendmsg", parent_sendmsg_probe))

    for label, probe in probes:
        assert_blocked(label, probe)

    child = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import socket

def assert_blocked(label, operation):
    try:
        operation()
    except AssertionError as exc:
        if "Network audit blocked" not in str(exc):
            raise
    else:
        raise SystemExit(label + " was not blocked")

assert_blocked("getaddrinfo", lambda: socket.getaddrinfo("child-audit.invalid", 443))
assert_blocked("gethostbyname", lambda: socket.gethostbyname("child-audit.invalid"))
assert_blocked("gethostbyname_ex", lambda: socket.gethostbyname_ex("child-audit.invalid"))
assert_blocked("gethostbyaddr", lambda: socket.gethostbyaddr("203.0.113.1"))
assert_blocked("getnameinfo", lambda: socket.getnameinfo(("203.0.113.1", 443), 0))
assert_blocked("reverse loopback lookup", lambda: socket.getnameinfo(("127.0.0.1", 443), 0))
assert_blocked("connect", lambda: socket.socket().connect(("203.0.113.1", 9)))
assert_blocked("connect_ex", lambda: socket.socket().connect_ex(("203.0.113.1", 9)))
assert_blocked(
    "sendto",
    lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(
        b"audit", ("203.0.113.1", 9)
    ),
)
if callable(getattr(socket.socket, "sendmsg", None)):
    def child_sendmsg_probe():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.sendmsg([b"audit"], [], 0, ("203.0.113.1", 9))
        finally:
            sock.close()
    assert_blocked("sendmsg", child_sendmsg_probe)
print("all supported Python network calls blocked")
""",
        ],
        capture_output=True,
        text=True,
        env=child_env,
        check=False,
    )
    if child.returncode != 0 or "all supported Python network calls blocked" not in child.stdout:
        raise RuntimeError(
            "Network audit guards were not active in a child Python process: "
            f"exit={child.returncode}; stdout={child.stdout!r}; stderr={child.stderr!r}"
        )

    return callable(getattr(socket.socket, "sendmsg", None))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run offline experiment tests with loopback-only socket and DNS guards."
    )
    parser.add_argument(
        "--experiments-root",
        type=Path,
        default=REPOSITORY_EXPERIMENTS_ROOT,
        help="Root containing fault-proxy/ and optionally scripts/ (default: this repository).",
    )
    args = parser.parse_args()
    experiments_root = args.experiments_root.resolve()

    test_dirs = [
        experiments_root / "fault-proxy" / "tests",
        experiments_root / "scripts" / "tests",
    ]
    test_dirs = [
        path for path in test_dirs
        if path.is_dir() and any(path.glob("test_*.py"))
    ]
    if not test_dirs:
        parser.error(f"No offline test directories found under {experiments_root}")

    import_roots = [
        experiments_root / "fault-proxy",
        experiments_root / "scripts",
    ]
    for path in reversed(import_roots):
        if path.is_dir():
            sys.path.insert(0, str(path))

    install_network_guard()

    suite = unittest.TestSuite()
    loader = unittest.defaultTestLoader
    for test_dir in test_dirs:
        suite.addTests(loader.discover(str(test_dir), pattern="test_*.py"))

    with tempfile.TemporaryDirectory(prefix="relayx-network-audit-") as bootstrap_dir:
        bootstrap_path = Path(bootstrap_dir)
        sitecustomize = bootstrap_path / "sitecustomize.py"
        sitecustomize.write_text(
            "import sys\n"
            f"sys.path.insert(0, {str(PROXY_ROOT)!r})\n"
            "from fault_proxy.network_guard import install_network_guard\n"
            "install_network_guard()\n",
            encoding="utf-8",
        )
        child_env = os.environ.copy()
        child_env["PYTHONPATH"] = _joined_python_path(
            [bootstrap_path, *import_roots, PROXY_ROOT],
            child_env.get("PYTHONPATH"),
        )
        os.environ["PYTHONPATH"] = child_env["PYTHONPATH"]
        sendmsg_supported = _verify_guard_blocks_non_loopback(child_env)

        sendmsg_status = "enabled" if sendmsg_supported else "not available on this platform"
        print(
            "Python-level offline network guard active (DNS APIs, bind, connect, connect_ex, "
            f"sendto; sendmsg={sendmsg_status}; child Python processes included). "
            "This is not an OS-level sandbox and does not constrain native extensions or "
            f"un-instrumented interpreters; tests: {', '.join(str(path) for path in test_dirs)}"
        )
        result = unittest.TextTestRunner(verbosity=2).run(suite)

    print(f"Tests run: {result.testsRun}; failures: {len(result.failures)}; errors: {len(result.errors)}")
    print(f"Observed loopback hosts: {', '.join(sorted(OBSERVED_HOSTS)) or '(none)'}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
