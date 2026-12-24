"""Best-effort Python-level network guard for offline test runs.

This monkeypatches selected standard-library socket APIs. It is useful for
catching accidental network calls in the test suite, including instrumented
Python child processes, but it is NOT an OS-level security boundary. Native
extensions, saved references, alternate runtimes, or un-instrumented processes
may bypass it. Never use this module as the sole control for live credentials.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Any

OBSERVED_HOSTS: set[str] = set()
_INSTALLED = False


def _host_value(address: Any) -> str:
    if isinstance(address, tuple) and address:
        host = address[0]
    else:
        host = address
    if isinstance(host, bytes):
        return host.decode("ascii", errors="replace")
    return str(host)


def _require_loopback(host: str, operation: str) -> None:
    try:
        is_loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise AssertionError(f"Network audit blocked non-loopback {operation}: {host!r}")
    OBSERVED_HOSTS.add(host)


def install_network_guard() -> None:
    global _INSTALLED
    if _INSTALLED:
        return

    original_getaddrinfo = socket.getaddrinfo
    original_gethostbyname = socket.gethostbyname
    original_gethostbyname_ex = socket.gethostbyname_ex
    original_bind = socket.socket.bind
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_sendto = socket.socket.sendto
    original_sendmsg = getattr(socket.socket, "sendmsg", None)

    def guarded_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host is None:
            raise AssertionError("Network audit blocked wildcard DNS resolution")
        host_text = _host_value(host)
        _require_loopback(host_text, "DNS lookup")
        results = original_getaddrinfo(host, *args, **kwargs)
        for result in results:
            _require_loopback(_host_value(result[4]), "DNS result")
        return results

    def guarded_gethostbyname(host: str) -> str:
        _require_loopback(host, "DNS lookup")
        result = original_gethostbyname(host)
        _require_loopback(result, "DNS result")
        return result

    def guarded_gethostbyname_ex(host: str) -> Any:
        _require_loopback(host, "DNS lookup")
        result = original_gethostbyname_ex(host)
        for resolved_host in result[2]:
            _require_loopback(resolved_host, "DNS result")
        return result

    def guarded_gethostbyaddr(host: str) -> Any:
        _require_loopback(host, "reverse DNS lookup")
        return "localhost", [], [host]

    def guarded_getnameinfo(address: Any, flags: int) -> Any:
        raise AssertionError(f"Network audit blocked reverse DNS lookup: {_host_value(address)!r}")

    def guarded_bind(sock: socket.socket, address: Any) -> Any:
        if sock.family != getattr(socket, "AF_UNIX", None):
            _require_loopback(_host_value(address), "bind")
        return original_bind(sock, address)

    def guarded_connect(sock: socket.socket, address: Any) -> Any:
        if sock.family != getattr(socket, "AF_UNIX", None):
            _require_loopback(_host_value(address), "connect")
        return original_connect(sock, address)

    def guarded_connect_ex(sock: socket.socket, address: Any) -> Any:
        if sock.family != getattr(socket, "AF_UNIX", None):
            _require_loopback(_host_value(address), "connect_ex")
        return original_connect_ex(sock, address)

    def guarded_sendto(sock: socket.socket, *args: Any, **kwargs: Any) -> Any:
        if sock.family != getattr(socket, "AF_UNIX", None):
            if not args:
                raise AssertionError("Network audit blocked sendto without a destination")
            _require_loopback(_host_value(args[-1]), "sendto")
        return original_sendto(sock, *args, **kwargs)

    socket.getaddrinfo = guarded_getaddrinfo
    socket.gethostbyname = guarded_gethostbyname
    socket.gethostbyname_ex = guarded_gethostbyname_ex
    socket.gethostbyaddr = guarded_gethostbyaddr
    socket.getnameinfo = guarded_getnameinfo
    socket.socket.bind = guarded_bind
    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    socket.socket.sendto = guarded_sendto

    if callable(original_sendmsg):
        def guarded_sendmsg(
            sock: socket.socket,
            buffers: Any,
            ancdata: Any = (),
            flags: int = 0,
            address: Any = None,
        ) -> Any:
            if sock.family != getattr(socket, "AF_UNIX", None) and address is not None:
                _require_loopback(_host_value(address), "sendmsg")
            return original_sendmsg(sock, buffers, ancdata, flags, address)

        socket.socket.sendmsg = guarded_sendmsg

    _INSTALLED = True
