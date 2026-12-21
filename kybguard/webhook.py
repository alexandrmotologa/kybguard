"""Anti-SSRF webhook validation (DNS-pinned) and HMAC-SHA256 signed n8n escalation dispatcher."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlparse, urlunparse

import httpx

from kybguard.config import Settings

# Carrier-grade NAT range (100.64.0.0/10) is not covered by Python's is_private on older minor builds.
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_METADATA_IPS = frozenset({"169.254.169.254", "100.100.100.200"})


class UnsafeWebhookURLError(ValueError):
    """Raised when an outbound webhook target fails SSRF policy validation."""


@dataclass(frozen=True)
class ValidatedTarget:
    original_url: str
    pinned_url: str
    hostname: str
    resolved_ip: str
    port: int
    host_header: str


@dataclass(frozen=True)
class WebhookResult:
    status: str  # delivered | failed | blocked
    signature: str
    http_status: int | None
    error_message: str | None


def _is_ip_blocked(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if str(ip_obj) in _METADATA_IPS:
        return True
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return True
    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK:
        return True
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped:
        return _is_ip_blocked(ip_obj.ipv4_mapped)
    return False


def resolve_and_pin_webhook_url(target_url: str, *, allow_http_for_tests: bool = False) -> ValidatedTarget:
    """Validate URL scheme, credentials, hostname, and DNS records; return a pinned target."""
    cleaned = target_url.strip()
    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    allowed_schemes = ("https", "http") if allow_http_for_tests else ("https",)
    if scheme not in allowed_schemes:
        raise UnsafeWebhookURLError("Webhook target URL must use HTTPS.")
    if parsed.username or parsed.password:
        raise UnsafeWebhookURLError("Webhook target URL must not include embedded credentials.")
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeWebhookURLError("Webhook target URL must include a valid hostname.")

    lower_host = hostname.lower()
    if not allow_http_for_tests and lower_host in {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
    }:
        raise UnsafeWebhookURLError("Webhook target host is blocked by SSRF policy.")

    default_port = 443 if scheme == "https" else 80
    port = parsed.port or default_port
    host_header = hostname if port == default_port else f"{hostname}:{port}"

    try:
        direct_ip = ipaddress.ip_address(hostname)
    except ValueError:
        direct_ip = None

    if direct_ip is not None:
        if not allow_http_for_tests and _is_ip_blocked(direct_ip):
            raise UnsafeWebhookURLError(f"Webhook IP address '{direct_ip}' is blocked by SSRF policy.")
        return ValidatedTarget(
            original_url=cleaned,
            pinned_url=cleaned,
            hostname=hostname,
            resolved_ip=str(direct_ip),
            port=port,
            host_header=host_header,
        )

    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeWebhookURLError(f"Could not resolve webhook hostname '{hostname}'.") from exc

    if not infos:
        raise UnsafeWebhookURLError(f"No IP records resolved for webhook hostname '{hostname}'.")

    validated_ips: list[str] = []
    for _, _, _, _, sockaddr in infos:
        resolved_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(resolved_str)
        except ValueError:
            continue
        if not allow_http_for_tests and _is_ip_blocked(ip_obj):
            raise UnsafeWebhookURLError(f"Webhook host '{hostname}' resolved to blocked address '{ip_obj}'.")
        validated_ips.append(str(ip_obj))

    if not validated_ips:
        raise UnsafeWebhookURLError(f"No valid IP records resolved for webhook hostname '{hostname}'.")

    chosen_ip = validated_ips[0]
    ip_host = f"[{chosen_ip}]" if ":" in chosen_ip else chosen_ip
    pinned_netloc = ip_host if port == default_port else f"{ip_host}:{port}"
    pinned_url = urlunparse(parsed._replace(netloc=pinned_netloc))

    return ValidatedTarget(
        original_url=cleaned,
        pinned_url=pinned_url,
        hostname=hostname,
        resolved_ip=chosen_ip,
        port=port,
        host_header=host_header,
    )


def validate_webhook_url(target_url: str, *, allow_http_for_tests: bool = False) -> str:
    """Backward-compatible wrapper returning the validated URL string."""
    return resolve_and_pin_webhook_url(target_url, allow_http_for_tests=allow_http_for_tests).original_url


def compute_hmac_signature(secret: str, timestamp: str, raw_body: bytes) -> str:
    """Compute `sha256=<hex>` HMAC signature over `<timestamp>.<raw_body>`."""
    message = timestamp.encode("utf-8") + b"." + raw_body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def dispatch_signed_webhook(
    settings: Settings,
    target_url: str,
    event_type: str,
    payload: dict[str, object],
    *,
    transport: httpx.BaseTransport | None = None,
) -> WebhookResult:
    """Validate URL against SSRF, pin resolved IP against DNS rebinding, sign HMAC-SHA256, and send."""
    try:
        target = resolve_and_pin_webhook_url(target_url, allow_http_for_tests=settings.allow_http_webhook)
    except UnsafeWebhookURLError as exc:
        return WebhookResult(status="blocked", signature="", http_status=None, error_message=str(exc))

    secret = settings.webhook_secret
    if not secret:
        return WebhookResult(
            status="blocked",
            signature="",
            http_status=None,
            error_message="KYBGUARD_WEBHOOK_SECRET is not configured on the server.",
        )

    timestamp = str(int(time.time()))
    raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    signature = compute_hmac_signature(secret, timestamp, raw_body)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "kybguard-webhook/1.0",
        "Host": target.host_header,
        "X-KYBGuard-Event": event_type,
        "X-KYBGuard-Timestamp": timestamp,
        "X-KYBGuard-Signature": signature,
    }

    # For real HTTPS traffic (no mock transport), pin the connection to the validated IP while
    # preserving original hostname via Host header and TLS SNI to defeat DNS rebinding (TOCTOU).
    use_pinned = transport is None and target.pinned_url != target.original_url
    request_url = target.pinned_url if use_pinned else target.original_url
    extensions = (
        {"sni_hostname": target.hostname} if use_pinned and request_url.startswith("https://") else None
    )

    try:
        with httpx.Client(timeout=6.0, follow_redirects=False, transport=transport) as client:
            response = client.post(
                request_url,
                content=raw_body,
                headers=headers,
                extensions=extensions,
            )
        if 200 <= response.status_code < 300:
            return WebhookResult(
                status="delivered",
                signature=signature,
                http_status=response.status_code,
                error_message=None,
            )
        return WebhookResult(
            status="failed",
            signature=signature,
            http_status=response.status_code,
            error_message=f"Target returned HTTP {response.status_code}.",
        )
    except httpx.HTTPError as exc:
        return WebhookResult(
            status="failed",
            signature=signature,
            http_status=None,
            error_message=f"Webhook transport error: {type(exc).__name__}",
        )
