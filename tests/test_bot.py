"""Run with: python -m unittest. No network and no keys needed."""
import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.update(
    TELEGRAM_TOKEN="1:test", OPENAI_API_KEY="test",
    SQLITE_PATH=str(Path(tempfile.mkdtemp()) / "audits.db"),
)
import app  # noqa: E402
from utils.db import insert_audit  # noqa: E402


class CommandsTest(unittest.TestCase):
    def handlers(self, command):
        return [h for h in app.app.handlers[0] if command in getattr(h, "commands", ())]

    def test_each_documented_command_has_one_handler(self):
        for command in ("audit", "audits", "history", "session", "chat", "reset"):
            self.assertEqual(len(self.handlers(command)), 1, command)

    def test_history_shows_a_saved_audit(self):
        insert_audit("ledger.xlsx", "{}", run_url="run/1", llm_summary="two alerts")
        sent = []

        async def reply_text(text):
            sent.append(text)

        update = SimpleNamespace(message=SimpleNamespace(reply_text=reply_text))
        asyncio.run(self.handlers("history")[0].callback(update, None))
        self.assertIn("ledger.xlsx", sent[0])
        self.assertIn("two alerts", sent[0])


if __name__ == "__main__":
    unittest.main()
