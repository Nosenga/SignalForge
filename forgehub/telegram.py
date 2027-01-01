"""Tiny Telegram Bot API client (urllib only). Errors never include the token."""

import json
import urllib.error
import urllib.request

API = "https://api.telegram.org"


class TelegramError(RuntimeError):
    def __init__(self, msg, code=None):
        super().__init__(msg)
        self.code = code


class Telegram:
    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = str(chat_id)

    def call(self, method: str, payload: dict = None, timeout: float = 15) -> dict:
        req = urllib.request.Request(f"{API}/bot{self.token}/{method}",
                                     data=json.dumps(payload or {}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            try:
                body = json.loads(body).get("description", body)
            except ValueError:
                pass
            raise TelegramError(f"HTTP {e.code}: {body}", e.code) from None
        except urllib.error.URLError as e:
            raise TelegramError(f"network error: {e.reason}") from None
        except (TimeoutError, OSError) as e:
            raise TelegramError(f"network error: {e}") from None

    def send(self, html: str) -> None:
        # Telegram caps a message at 4096 characters
        for i in range(0, max(len(html), 1), 3900):
            self.call("sendMessage", {"chat_id": self.chat_id, "text": html[i:i + 3900],
                                      "parse_mode": "HTML", "disable_web_page_preview": True})

    def updates(self, offset: int, timeout: int = 50) -> list:
        res = self.call("getUpdates", {"offset": offset, "timeout": timeout,
                                       "allowed_updates": ["message"]}, timeout=timeout + 10)
        return res.get("result", [])
