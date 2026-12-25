import re
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit


_UNRESERVED = frozenset(
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
)
_ESCAPE = re.compile(r"%([0-9a-fA-F]{2})")
_BAD_ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")
_TRACKING_KEYS = {"fbclid", "gclid", "dclid", "msclkid", "yclid", "mc_cid", "mc_eid"}


def _normalize_escapes(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        char = chr(int(match.group(1), 16))
        return char if char in _UNRESERVED else "%" + match.group(1).upper()

    return _ESCAPE.sub(replace, value)


def _is_tracking_parameter(key: str) -> bool:
    lowered = key.lower()
    return lowered.startswith("utm_") or lowered in _TRACKING_KEYS


def normalize_url(url: str, strip_tracking_params: bool = True) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("URL must be a non-empty string")

    value = url.strip()
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise ValueError("URL has an invalid host or port") from exc

    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError("URL scheme must be http or https")
    if not hostname:
        raise ValueError("URL must include a hostname")
    if parts.username is not None or parts.password is not None:
        raise ValueError("URLs containing credentials are not supported")
    if _BAD_ESCAPE.search(parts.path) or _BAD_ESCAPE.search(parts.query):
        raise ValueError("URL contains a malformed percent escape")

    hostname = hostname.rstrip(".")
    if not hostname:
        raise ValueError("URL must include a hostname")

    if ":" in hostname:
        host = f"[{hostname.lower()}]"
    else:
        try:
            host = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise ValueError("URL hostname is not a valid IDN") from exc

    if port is not None and not (scheme == "http" and port == 80) and not (
        scheme == "https" and port == 443
    ):
        host = f"{host}:{port}"

    path = _normalize_escapes(parts.path or "/")
    if path != "/":
        path = path[:-1] if path.endswith("/") else path
    path = quote(path, safe="/%:@!$&'()*+,;=-._~")

    query = [
        (key, val)
        for key, val in parse_qsl(parts.query, keep_blank_values=True)
        if not strip_tracking_params or not _is_tracking_parameter(key)
    ]
    query.sort()
    normalized_query = urlencode(query, doseq=True, safe="~")

    return urlunsplit((scheme, host, path, normalized_query, ""))
