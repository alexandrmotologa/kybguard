"""Anti-SSRF webhook validation and HMAC-SHA256 signed n8n escalation dispatcher."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import socket
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx

from kybguard.config import Settings

# Carrier-grade NAT range (100.64.0.0/10) is not covered by Python's is_private on older minor builds.
_CGNAT_NETWORK = ipaddress.ip_network("100.64.0.0/10")
_METADATA_IPS = frozenset({"169.254.169.254", "100.100.100.200"})


class UnsafeWebhookURLError(ValueError):
    """Raised when an outbound webhook target fails SSRF policy validation."""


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


def validate_webhook_url(target_url: str, *, allow_http_for_tests: bool = False) -> str:
    """Validate URL scheme, credentials, hostname, and resolved IP addresses against SSRF."""
    parsed = urlparse(target_url.strip())
    allowed_schemes = ("https", "http") if allow_http_for_tests else ("https",)
    if parsed.scheme.lower() not in allowed_schemes:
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

    try:
        direct_ip = ipaddress.ip_address(hostname)
    except ValueError:
        direct_ip = None

    if direct_ip is not None:
        if not allow_http_for_tests and _is_ip_blocked(direct_ip):
            raise UnsafeWebhookURLError(f"Webhook IP address '{direct_ip}' is blocked by SSRF policy.")
        return target_url.strip()

    try:
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeWebhookURLError(f"Could not resolve webhook hostname '{hostname}'.") from exc

    if not infos:
        raise UnsafeWebhookURLError(f"No IP records resolved for webhook hostname '{hostname}'.")

    for _, _, _, _, sockaddr in infos:
        resolved_str = sockaddr[0]
        try:
            ip_obj = ipaddress.ip_address(resolved_str)
        except ValueError:
            continue
        if not allow_http_for_tests and _is_ip_blocked(ip_obj):
            raise UnsafeWebhookURLError(f"Webhook host '{hostname}' resolved to blocked address '{ip_obj}'.")

    return target_url.strip()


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
    """Validate URL against SSRF, sign payload with HMAC-SHA256, and send without redirects."""
    try:
        clean_url = validate_webhook_url(target_url, allow_http_for_tests=settings.allow_http_webhook)
    except UnsafeWebhookURLError as exc:
        return WebhookResult(status="blocked", signature="", http_status=None, error_message=str(exc))

    secret = settings.webhook_secret or "kybguard-ephemeral-signing-key"
    timestamp = str(int(time.time()))
    raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    signature = compute_hmac_signature(secret, timestamp, raw_body)

    headers = {
        "Content-Type": "application/json",
        "User-Agent": "kybguard-webhook/1.0",
        "X-KYBGuard-Event": event_type,
        "X-KYBGuard-Timestamp": timestamp,
        "X-KYBGuard-Signature": signature,
    }

    try:
        with httpx.Client(timeout=6.0, follow_redirects=False, transport=transport) as client:
            response = client.post(clean_url, content=raw_body, headers=headers)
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
