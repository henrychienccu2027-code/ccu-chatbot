"""Streamlit AppTest：無金鑰與模擬成功／失敗路徑，不發出網路請求。"""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from streamlit.testing.v1 import AppTest

from knowledge import Index, chunk_document
from rag import Answer, Hit

ROOT = Path(__file__).resolve().parents[1]


class UiTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {
            "OPENAI_API_KEY": "offline-test-placeholder", "OPENAI_GENERATION_MODEL": "mock",
            "OPENAI_EMBEDDING_MODEL": "mock",
        })
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_missing_key_shows_setup_message(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}):
            app = AppTest.from_file(str(ROOT / "appp.py")).run()
            self.assertEqual(len(app.exception), 0)
            self.assertIn("OPENAI_API_KEY", app.warning[0].value)
            self.assertEqual(len(app.chat_input), 0)

    def test_answer_sources_rerun_and_clear(self):
        chunk = chunk_document("招生資訊.TXT", "2026入學資訊:\n甲組：12名")[0]
        answer = Answer("歷史文件記載甲組 12 名。[S1]", [Hit(chunk, 0.8)], ["S1"])
        with patch("openai.OpenAI"), patch("knowledge.build_index", return_value=Index([chunk], np.array([[1, 0]]))), \
                patch("rag.ask", return_value=answer) as ask_mock:
            app = AppTest.from_file(str(ROOT / "appp.py")).run()
            app.chat_input[0].set_value("甲組名額？").run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.session_state["daily_count"], 1)
            self.assertEqual(app.session_state["messages"][-1]["citations"], ["S1"])
            self.assertTrue(any("招生資訊.TXT" in m.value for m in app.markdown))
            app.run()
            self.assertEqual(ask_mock.call_count, 1)
            app.sidebar.button[0].click().run()
            self.assertEqual(len(app.session_state["messages"]), 1)
            self.assertEqual(app.session_state["daily_count"], 1)

    def test_error_hides_details_and_preserves_count(self):
        with patch("openai.OpenAI"), patch("knowledge.build_index", side_effect=ValueError("private-test-marker")):
            app = AppTest.from_file(str(ROOT / "appp.py")).run()
            app.chat_input[0].set_value("招生？").run()
            self.assertEqual(len(app.exception), 0)
            self.assertEqual(app.session_state["daily_count"], 0)
            self.assertEqual(len(app.session_state["messages"]), 1)
            self.assertIn("本次未扣", app.error[0].value)
            self.assertNotIn("private-test-marker", app.error[0].value)


if __name__ == "__main__":
    unittest.main()
