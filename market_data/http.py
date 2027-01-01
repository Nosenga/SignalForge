"""Tiny JSON-over-HTTPS helper using only the standard library (no extra pip installs)."""
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, Optional

from .base import ProviderError


def get_json(url: str, params: Optional[Dict] = None, headers: Optional[Dict] = None, timeout: float = 20):
    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"Accept": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        try:
            msg = json.loads(body).get("message") or json.loads(body).get("errorMessage") or body
        except Exception:
            msg = body
        raise ProviderError(f"HTTP {e.code}: {msg}")
    except urllib.error.URLError as e:
        raise ProviderError(f"Network error: {e.reason}")
    except json.JSONDecodeError:
        raise ProviderError("Provider returned a non-JSON response")
