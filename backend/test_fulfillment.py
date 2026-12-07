import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import HTTPException

from backend import app


class FulfillmentTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(app, STORE=root / "chats.json", AUTH_DB=root / "auth.db",
                                         LEGAL_DIR=root, CHATS={}, ALLOW_MOCK_PAY=True))
        self.enterContext(patch.dict(os.environ, {"AITUNNEL_API_KEY": "test-key"}))
        self.enterContext(patch.object(app.yookassa, "configured", return_value=False))
        self.enterContext(patch.object(app, "_model_catalog", return_value=app.MODEL_OPTIONS))
        self.enterContext(patch.object(app, "_rate_limit"))
        self.balance = self.enterContext(patch.object(app.requests, "get"))
        self.balance.return_value.json.return_value = {"balance": 500}
        self.model = self.enterContext(patch.object(app, "_client")).return_value.chat.completions.create
        self.answer("Original text")
        app._init_auth()
        self.user = {"id": "u"}
        with app._auth_connection() as db:
            db.execute("INSERT INTO users VALUES ('u','test@example.org','x',0)")
            db.execute("INSERT INTO account_credits VALUES ('grant','u',10000,'test-grant',0)")
        self.cid = app._new_chat("u")["id"]
        self.settings = app.Settings()

    def answer(self, text, finish_reason="stop"):
        msg = SimpleNamespace(content=text, annotations=[])
        self.model.return_value = SimpleNamespace(choices=[SimpleNamespace(message=msg, finish_reason=finish_reason)])

    def quote(self):
        return app.create_quote(app.QuoteRequest(chat_id=self.cid, prompt="topic", settings=self.settings),
                                None, self.user)["id"]

    def pay(self, order):
        return app.pay_order(order, app.PaymentRequest(credit_rub=100), self.user)

    def generate(self, order):
        return app.send_message(self.cid, app.PromptRequest(order_id=order, prompt="topic", settings=self.settings),
                                None, self.user)

    def edit(self, index=None):
        return app.revise(self.cid, app.ReviseRequest(section_index=index, instruction="edit", settings=self.settings),
                          None, self.user)

    def test_unavailable_balance_prevents_debit_and_card_creation(self):
        order = self.quote()
        with patch.object(app.yookassa, "configured", return_value=True), patch.object(app.yookassa, "request") as card:
            for result in ({"balance": 0}, {"balance": 100, "budget": 0}, {}):
                self.balance.return_value.json.return_value = result
                with self.assertRaises(HTTPException) as error:
                    self.pay(order)
                self.assertEqual(error.exception.status_code, 503)
            card.assert_not_called()
        with app._auth_connection() as db:
            self.assertEqual(app._credit_balance(db, "u"), 10000)
            self.assertEqual(db.execute("SELECT status FROM orders").fetchone()[0], "awaiting_payment")

    def test_paid_retry_and_free_edit_quota(self):
        order = self.quote()
        self.pay(order)
        self.answer(" ")
        with self.assertLogs(app.logger, level="ERROR"), self.assertRaises(HTTPException):
            self.generate(order)
        self.assertEqual(app.get_chat(self.cid, self.user)["pending_order_id"], order)
        self.assertEqual(app.CHATS[self.cid]["history"], [])
        self.answer("Work")
        self.generate(order)
        self.generate(order)
        self.assertEqual(len(app.CHATS[self.cid]["history"]), 2)
        self.assertEqual(self.model.call_count, 3)
        self.answer(" ")
        with self.assertLogs(app.logger, level="ERROR"), self.assertRaises(HTTPException):
            self.edit()
        self.answer("Edited")
        for remaining in (2, 1, 0):
            self.assertEqual(self.edit()["free_edits_remaining"], remaining)
        with self.assertRaises(HTTPException):
            self.edit()
        self.assertEqual(app._load()[self.cid]["free_edits_remaining"], 0)
        with app._auth_connection() as db:
            self.assertEqual(app._credit_balance(db, "u"), 9900)

    def test_empty_search_result_is_retried_without_search(self):
        order = self.quote()
        self.pay(order)
        self.model.side_effect = [SimpleNamespace(choices=[]), self.model.return_value]
        result = self.generate(order)
        self.assertEqual(result["history"][-1]["content"], "Original text")
        first, retry = self.model.call_args_list
        self.assertIn("tools", first.kwargs)
        self.assertNotIn("tools", retry.kwargs)
        self.assertEqual(app.get_order(order, self.user)["status"], "completed")

    def test_truncated_or_invisible_response_cannot_complete_order(self):
        order = self.quote()
        self.pay(order)
        for content, reason in (("Cut off halfway", "length"), ("---\n\u200b", "stop")):
            self.answer(content, reason)
            with self.assertLogs(app.logger), self.assertRaises(HTTPException):
                self.generate(order)
            self.assertEqual(app.get_chat(self.cid, self.user)["pending_order_id"], order)
            self.assertEqual(app._load()[self.cid]["history"], [])

    def test_save_failure_keeps_order_retryable_and_edit_unused(self):
        order = self.quote()
        self.pay(order)
        with patch.object(app, "_save", side_effect=OSError), self.assertLogs(app.logger), self.assertRaises(HTTPException):
            self.generate(order)
        self.assertEqual(app.CHATS[self.cid]["history"], [])
        self.assertEqual(app.get_chat(self.cid, self.user)["pending_order_id"], order)
        self.generate(order)
        with patch.object(app, "_save", side_effect=OSError), self.assertLogs(app.logger), self.assertRaises(HTTPException):
            self.edit()
        self.assertEqual(app.CHATS[self.cid]["free_edits_remaining"], 3)
        self.assertEqual(len(app._load()[self.cid]["history"]), 2)

    def test_completed_legacy_order_with_empty_reply_can_be_retried(self):
        order = self.quote()
        self.pay(order)
        app._set_order_status(order, "completed")
        app.CHATS[self.cid]["history"] = [
            {"role": "user", "content": "topic", "api": "topic"},
            {"role": "assistant", "content": "", "api": ""},
        ]
        app._save()
        self.assertEqual(app.get_chat(self.cid, self.user)["pending_order_id"], order)
        self.answer("Recovered work")
        recovered = self.generate(order)
        self.assertEqual([m["content"] for m in recovered["history"]], ["topic", "Recovered work"])
        self.assertIsNone(app.get_chat(self.cid, self.user)["pending_order_id"])
        self.assertEqual(recovered["free_edits_remaining"], 3)
        with app._auth_connection() as db:
            self.assertEqual(app._credit_balance(db, "u"), 9900)

    def test_completed_order_with_text_stays_completed(self):
        order = self.quote()
        self.pay(order)
        self.generate(order)
        app.CHATS[self.cid]["history"][-1].pop("order_id")
        self.assertIsNone(app.get_chat(self.cid, self.user)["pending_order_id"])
        self.assertEqual(app.get_order(order, self.user)["status"], "completed")

    def test_word_download_requires_text_and_returns_document(self):
        order = self.quote()
        self.pay(order)
        with self.assertRaises(HTTPException) as error:
            app.download(self.cid, "docx", self.user)
        self.assertEqual(error.exception.status_code, 404)
        self.generate(order)
        response = app.download(self.cid, "docx", self.user)
        self.assertEqual(response.media_type, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        with ZipFile(BytesIO(response.body)) as document:
            self.assertIn(b"Original text", document.read("word/document.xml"))

    def test_plan_and_section_share_quota_and_preserve_progress(self):
        self.settings.work_type = next(iter(app.LONG_WORKS))
        self.answer('[{"title":"Intro","words":50},{"title":"End","words":50}]')
        order = self.quote()
        self.pay(order)
        self.generate(order)
        self.edit()
        self.answer("First section")
        app.write_work(self.cid, app.WriteRequest(settings=self.settings, section_indices=[0]), None, self.user)
        self.generate(order)
        self.assertIn("0", app.CHATS[self.cid]["lw"]["written"])
        self.answer("Revised first section")
        self.assertFalse(self.edit(0)["lw"]["final"])
        self.answer("Final section")
        result = app.write_work(self.cid, app.WriteRequest(settings=self.settings), None, self.user)
        self.assertIn("Revised first section", result["lw"]["final"])
        self.answer("Revised final section")
        result = self.edit(1)
        self.assertIn("Revised final section", result["lw"]["final"])
        self.assertEqual(result["free_edits_remaining"], 0)

    def test_failed_section_save_does_not_skip_section_on_retry(self):
        self.settings.work_type = next(iter(app.LONG_WORKS))
        order = self.quote()
        self.pay(order)
        self.answer('[{"title":"Intro","words":50},{"title":"End","words":50}]')
        self.generate(order)
        self.answer("First section")
        body = app.WriteRequest(settings=self.settings, section_indices=[0])
        app.write_work(self.cid, body, None, self.user)
        self.answer("Second section")
        body.section_indices = None
        with patch.object(app, "_save", side_effect=OSError), self.assertLogs(app.logger), self.assertRaises(HTTPException):
            app.write_work(self.cid, body, None, self.user)
        self.assertEqual(list(app.CHATS[self.cid]["lw"]["written"]), ["0"])
        self.answer("Second section after retry")
        work = app.write_work(self.cid, body, None, self.user)
        self.assertIn("Second section after retry", work["lw"]["final"])
        self.assertEqual(app.get_order(order, self.user)["status"], "completed")
