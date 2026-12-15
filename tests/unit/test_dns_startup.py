from types import SimpleNamespace
from unittest.mock import Mock

import dns.resolver
import pytest
from dnslib import RCODE, DNSRecord

from localstack.dns import server


@pytest.fixture
def resolver(monkeypatch):
    resolver = Mock(nameservers=["127.0.0.1", "::1", "127.0.0.11", "192.0.2.1"])
    monkeypatch.setattr(dns.resolver, "Resolver", Mock(return_value=resolver))
    monkeypatch.setattr(server.config, "DNS_SERVER", None)
    monkeypatch.setattr(server.config, "DNS_VERIFICATION_DOMAIN", None)
    server.get_available_dns_server.cache_clear()
    yield resolver
    server.get_available_dns_server.cache_clear()


def test_discovery_without_probe(resolver):
    assert server.get_fallback_dns_server() == "127.0.0.11"
    resolver.resolve.assert_not_called()


def test_explicit_server_bypasses_discovery(resolver, monkeypatch):
    monkeypatch.setattr(server.config, "DNS_SERVER", "192.0.2.2")
    assert server.get_fallback_dns_server() == "192.0.2.2"
    dns.resolver.Resolver.assert_not_called()


def test_optional_probe(resolver, monkeypatch):
    monkeypatch.setattr(server.config, "DNS_VERIFICATION_DOMAIN", "check.test")
    resolver.resolve.side_effect = [dns.exception.Timeout(), Mock()]
    assert server.get_fallback_dns_server() == "192.0.2.1"
    resolver.resolve.assert_called_with("check.test", "A", lifetime=3)


def test_offline_dns(resolver, monkeypatch):
    dns.resolver.Resolver.side_effect = dns.resolver.NoResolverConfiguration()
    assert server.get_fallback_dns_server() is None
    udp = Mock()
    monkeypatch.setattr(server.dns.query, "udp", udp)
    monkeypatch.setattr(server.config, "DNS_RESOLVE_IP", server.LOCALHOST_IP)
    monkeypatch.setattr(server, "list_network_interface_details", Mock(side_effect=OSError()))
    local = server.Resolver(None)
    for pattern in server.NAME_PATTERNS_POINTING_TO_LOCALSTACK:
        local.add_host_pointing_to_localstack(pattern)
    handler = SimpleNamespace(client_address=("127.0.0.1", 12345))
    for name in ("localhost.localstack.cloud", "s3.localhost.localstack.cloud"):
        answer = local.resolve(DNSRecord.question(name), handler)
        assert str(answer.rr[0].rdata) == server.LOCALHOST_IP
    assert (
        local.resolve(DNSRecord.question("external.test"), handler).header.rcode == RCODE.SERVFAIL
    )
    udp.assert_not_called()


def test_no_public_fallback(resolver):
    resolver.nameservers = ["127.0.0.1", "::1"]
    assert server.get_fallback_dns_server() is None
    resolver.resolve.assert_not_called()


def test_start_local_server_without_upstream(resolver, monkeypatch):
    resolver.nameservers = []
    start = Mock()
    monkeypatch.setattr(server, "DNS_SERVER", None)
    monkeypatch.setattr(server.config, "DNS_ADDRESS", "0.0.0.0")
    monkeypatch.setattr(server, "port_can_be_bound", Mock(return_value=True))
    monkeypatch.setattr(server, "start_server", start)
    server.start_dns_server(port=5353, asynchronous=True)
    start.assert_called_once_with(port=5353, host="0.0.0.0", upstream_dns=None)
