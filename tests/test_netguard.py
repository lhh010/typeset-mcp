import unittest

from typeset_mcp.netguard import (
    BlockedAddressError,
    GuardedHTTPConnection,
    GuardedHTTPSConnection,
    assert_url_allowed,
    build_opener,
    is_blocked_address,
)


class GuardRangesTest(unittest.TestCase):
    def test_guarded_addresses(self):
        for address in (
            "127.0.0.1",
            "0.0.0.0",
            "10.1.2.3",
            "172.31.255.255",
            "192.168.0.1",
            "169.254.169.254",
            "100.64.0.1",
            "224.0.0.1",
            "255.255.255.255",
            "::1",
            "fe80::1",
            "fc00::1",
            "ff02::1",
        ):
            self.assertTrue(is_blocked_address(address), address)

    def test_public_addresses_pass(self):
        for address in ("8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:4700::1111"):
            self.assertFalse(is_blocked_address(address), address)

    def test_unparseable_is_guarded(self):
        self.assertTrue(is_blocked_address("not-an-ip"))


class AssertUrlTest(unittest.TestCase):
    def test_scheme_rejected(self):
        for url in ("file:///C:/Windows/win.ini", "ftp://example.com/x"):
            with self.assertRaises(BlockedAddressError):
                assert_url_allowed(url)

    def test_literal_private_ip_rejected(self):
        for url in (
            "http://169.254.169.254/latest/meta-data/",
            "http://127.0.0.1:8080/x",
            "http://[::1]/x",
        ):
            with self.assertRaises(BlockedAddressError):
                assert_url_allowed(url)

    def test_public_literal_ip_passes(self):
        assert_url_allowed("http://93.184.216.34/x")

    def test_localhost_rejected(self):
        with self.assertRaises(BlockedAddressError):
            assert_url_allowed("http://localhost/x")


class GuardedConnectionTest(unittest.TestCase):
    def test_http_connection_refuses_before_connecting(self):
        connection = GuardedHTTPConnection("127.0.0.1", 80)
        with self.assertRaises(BlockedAddressError):
            connection.connect()

    def test_https_connection_refuses_before_connecting(self):
        connection = GuardedHTTPSConnection("169.254.169.254", 443)
        with self.assertRaises(BlockedAddressError):
            connection.connect()

    def test_guarded_opener_installs_handlers(self):
        opener = build_opener(False)
        names = {handler.__class__.__name__ for handler in opener.handlers}
        self.assertIn("GuardedHTTPHandler", names)
        self.assertIn("GuardedHTTPSHandler", names)
        self.assertIn("GuardedRedirectHandler", names)


if __name__ == "__main__":
    unittest.main()
