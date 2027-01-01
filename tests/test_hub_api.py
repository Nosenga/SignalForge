"""Offline tests for the Forge Hub routes (hub_api.py) and the SignalForge tag on Telegram messages.

    python -m unittest discover -s tests -v
"""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _testenv  # noqa: E402
os.environ["FORGE_HUB_KEY"] = "test-hub-key"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

import hub_api  # noqa: E402
import main  # noqa: E402
import notifier  # noqa: E402
from database import SessionLocal  # noqa: E402
from models import Signal, Strategy  # noqa: E402

KEY = {"X-Forge-Hub-Key": "test-hub-key"}


class HubApiTests(unittest.TestCase):
    def setUp(self):
        self.state = Path(_testenv.TMP_DIR) / "hub_state.json"
        self.patch = mock.patch.object(hub_api, "STATE_FILE", self.state)
        self.patch.start()
        # settings may already be loaded by an earlier test module, so set the key directly too
        self.key_patch = mock.patch.object(hub_api.settings, "forge_hub_key", "test-hub-key")
        self.key_patch.start()
        if self.state.exists():
            self.state.unlink()
        self.client = TestClient(main.app)
        db = SessionLocal()
        db.query(Signal).delete()
        db.commit()
        db.close()

    def tearDown(self):
        self.patch.stop()
        self.key_patch.stop()

    def test_key_required(self):
        self.assertEqual(self.client.get("/api/hub/status").status_code, 403)
        self.assertEqual(self.client.get("/api/hub/status", headers={"X-Forge-Hub-Key": "nope"}).status_code, 403)
        self.assertEqual(self.client.post("/api/hub/pause").status_code, 403)
        self.assertFalse(hub_api.is_paused())

    def test_blank_key_turns_routes_off(self):
        with mock.patch.object(hub_api.settings, "forge_hub_key", ""):
            self.assertEqual(self.client.get("/api/hub/status", headers={"X-Forge-Hub-Key": ""}).status_code, 403)

    def test_pause_resume(self):
        self.assertFalse(self.client.get("/api/hub/status", headers=KEY).json()["paused"])
        self.client.post("/api/hub/pause", headers=KEY)
        self.assertTrue(hub_api.is_paused())
        self.assertTrue(self.client.get("/api/hub/status", headers=KEY).json()["paused"])
        self.client.post("/api/hub/resume", headers=KEY)
        self.assertFalse(hub_api.is_paused())

    def test_today_counts_only_today(self):
        db = SessionLocal()
        strat = db.query(Strategy).first() or Strategy(name="T")
        db.add(strat)
        db.commit()
        now = datetime.now(timezone.utc)

        def sig(status, closed_at, r):
            payload = {"result": {"r": r}} if r is not None else {}
            db.add(Signal(strategy_id=strat.id, symbol="XAUUSD", side="BUY", entry_price=1, sl_price=0.5,
                          tp_price=2, status=status, timestamp=now, received_at=now,
                          closed_at=closed_at, raw_payload=json.dumps(payload)))
        sig("WIN", now, 2.0)
        sig("LOSS", now, -1.0)
        sig("LOSS", now - timedelta(days=2), -1.0)     # an older loss is not today
        sig("PENDING", None, None)
        db.commit()
        db.close()
        d = self.client.get("/api/hub/today", headers=KEY).json()
        self.assertEqual((d["closed"], d["wins"], d["losses"], d["net_r"], d["open"]), (2, 1, 1, 1.0, 1))


class TagTests(unittest.TestCase):
    def test_messages_are_tagged(self):
        with mock.patch.object(notifier, "enabled", return_value=True), \
             mock.patch.object(notifier, "_call") as call:
            notifier.send("hello")
        self.assertTrue(call.call_args[0][1]["text"].startswith(notifier.TAG))


if __name__ == "__main__":
    unittest.main()
