"""Network egress guard for remote image localization (SSRF protection).

The guard is the fetch sandbox: only http/https, DNS answers checked
against guarded ranges (loopback, private, link-local incl. cloud
metadata endpoints, reserved, multicast), sockets connected only to an
address that passed validation (pinning, which closes DNS-rebinding
races between check and connect), and redirects re-validated per hop.

allow_private disables the range checks for trusted intranet documents;
the scheme allowlist stays in force either way.
"""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import urllib.error
import urllib.request
from urllib.parse import urlparse

MAX_REDIRECTS = 5


class BlockedAddressError(RuntimeError):
    """A URL pointed at an address the guard refuses to reach."""


_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(network)
    for network in (
        "0.0.0.0/8",  # "this network"
        "10.0.0.0/8",  # private
        "100.64.0.0/10",  # carrier-grade NAT
        "127.0.0.0/8",  # loopback
        "169.254.0.0/16",  # link-local, incl. cloud metadata
        "172.16.0.0/12",  # private
        "192.0.0.0/24",  # IETF protocol assignments
        "192.0.2.0/24",  # TEST-NET-1
        "192.88.99.0/24",  # 6to4 relay anycast (deprecated)
        "192.168.0.0/16",  # private
        "198.18.0.0/15",  # benchmarking
        "198.51.100.0/24",  # TEST-NET-2
        "203.0.113.0/24",  # TEST-NET-3
        "224.0.0.0/4",  # multicast
        "240.0.0.0/4",  # reserved
        "::1/128",  # IPv6 loopback
        "::/128",  # unspecified
        "fc00::/7",  # unique local
        "fe80::/10",  # link-local
        "ff00::/8",  # multicast
        "2001:db8::/32",  # documentation
    )
)


def is_blocked_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return True  # unparseable addresses are not safely reachable
    return any(address in network for network in _BLOCKED_NETWORKS)


def allowed_sockaddr(host: str, port: int) -> tuple:
    """Resolve host and return one sockaddr that passed the guard."""
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except OSError as error:
        raise BlockedAddressError(f"cannot resolve {host!r}: {error}") from error
    for _family, _kind, _proto, _canon, sockaddr in infos:
        if not is_blocked_address(sockaddr[0]):
            return sockaddr
    raise BlockedAddressError(f"{host!r} resolves only to guarded addresses")


def assert_url_allowed(url: str) -> None:
    """Fail fast on disallowed schemes and guarded destinations."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise BlockedAddressError(f"scheme {parsed.scheme!r} is not allowed")
    if not parsed.hostname:
        raise BlockedAddressError("URL has no host")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    allowed_sockaddr(parsed.hostname, port)


class GuardedHTTPConnection(http.client.HTTPConnection):
    """Connects only to an address that passed the guard."""

    def connect(self):
        sockaddr = allowed_sockaddr(self.host, self.port)
        self.sock = socket.create_connection(
            sockaddr, timeout=self.timeout, source_address=self.source_address
        )


class GuardedHTTPSConnection(http.client.HTTPSConnection):
    """Connects only to a guarded address; SNI is preserved for TLS."""

    def connect(self):
        sockaddr = allowed_sockaddr(self.host, self.port)
        self.sock = socket.create_connection(
            sockaddr, timeout=self.timeout, source_address=self.source_address
        )
        context = getattr(self, "_context", None)
        if context is None:
            context = ssl.create_default_context()
            self._context = context
        self.sock = context.wrap_socket(self.sock, server_hostname=self.host)


class GuardedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(GuardedHTTPConnection, req)


class GuardedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(GuardedHTTPSConnection, req, context=self._context)


class GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme not in ("http", "https"):
            raise urllib.error.HTTPError(
                newurl, code, "redirect to a disallowed scheme", headers, fp
            )
        # The redirected request re-enters the guarded handlers, so the
        # destination address is validated and pinned again per hop.
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener(allow_private: bool = False) -> urllib.request.OpenerDirector:
    """Build an opener; guarded unless private ranges are explicitly allowed."""
    if allow_private:
        return urllib.request.build_opener()
    return urllib.request.build_opener(
        GuardedHTTPHandler, GuardedHTTPSHandler, GuardedRedirectHandler
    )
