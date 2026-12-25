import pytest

from backend.services.url_normalization import normalize_url


def test_normalization_canonicalizes_host_port_query_and_tracking():
    assert normalize_url(
        " HTTPS://Example.COM.:443/a/%7euser/?utm_source=mail&b=2&a=1#section "
    ) == "https://example.com/a/~user?a=1&b=2"


def test_normalization_preserves_ipv6_and_nondefault_port():
    assert normalize_url("http://[2001:DB8::1]:8080/path/") == (
        "http://[2001:db8::1]:8080/path"
    )
    assert normalize_url("https://bücher.example/") == "https://xn--bcher-kva.example/"


def test_normalization_rejects_credentials_and_unsupported_scheme():
    with pytest.raises(ValueError, match="credentials"):
        normalize_url("https://user:secret@example.com/path")
    with pytest.raises(ValueError, match="scheme"):
        normalize_url("ftp://example.com/path")
    with pytest.raises(ValueError, match="percent escape"):
        normalize_url("https://example.com/%zz")


def test_tracking_parameter_removal_can_be_disabled():
    assert normalize_url(
        "https://example.com/?utm_source=test", strip_tracking_params=False
    ) == "https://example.com/?utm_source=test"
