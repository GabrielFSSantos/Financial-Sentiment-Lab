"""HTTP helpers para scrapers."""

from __future__ import annotations

import time
from typing import Mapping

import requests

DEFAULT_HEADERS: Mapping[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; FinancialSentimentLab/1.0; +https://github.com)"
    ),
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

_HTTP_TO_HTTPS_HOSTS = (
    "www.arsesp.sp.gov.br",
)


def normalize_fetch_url(url: str) -> str:
    """Alguns portais públicos recusam HTTP plano mas aceitam HTTPS."""
    raw = str(url or "").strip()
    if raw.startswith("http://"):
        host = raw.split("/")[2].lower()
        if host in _HTTP_TO_HTTPS_HOSTS:
            return "https://" + raw[len("http://") :]
    return raw


def fetch_get(
    url: str,
    *,
    timeout: float,
    headers: Mapping[str, str] | None = None,
) -> requests.Response:
    url = normalize_fetch_url(url)
    response = requests.get(
        url,
        timeout=timeout,
        headers={**DEFAULT_HEADERS, **(headers or {})},
    )
    response.raise_for_status()
    response.encoding = response.encoding or "utf-8"
    return response


def fetch_text(
    url: str,
    *,
    timeout: float,
    headers: Mapping[str, str] | None = None,
) -> str:
    return fetch_get(url, timeout=timeout, headers=headers).text


def fetch_post_json(
    url: str,
    *,
    payload: Mapping[str, object],
    timeout: float,
    headers: Mapping[str, str] | None = None,
) -> dict:
    response = requests.post(
        url,
        json=dict(payload),
        timeout=timeout,
        headers={**DEFAULT_HEADERS, "Content-Type": "application/json", **(headers or {})},
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("resposta JSON inválida")
    return data


def sleep(delay_seconds: float) -> None:
    if delay_seconds > 0:
        time.sleep(delay_seconds)
