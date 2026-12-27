"""Unit tests for EZAN's IMAP/SMTP Email & Draft-First DM module."""

import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import MagicMock, patch

from core.comms import (
    CommsDraftStore,
    CommsManager,
    EmailClient,
    InstagramClient,
    TelegramClient,
    TelegramUserClient,
    _extract_body_text,
    classify_priority,
    validate_email_address,
)
from core.tools import JarvisTools


class TestCommsModule(unittest.TestCase):
    def test_email_validation_and_crlf_guard(self):
        ok, _ = validate_email_address("biruk@example.com")
        self.assertTrue(ok)
        ok, _ = validate_email_address("bad-email")
        self.assertFalse(ok)
        ok, _ = validate_email_address("a@b.com\r\nBcc: evil@x.com")
        self.assertFalse(ok)

    def test_priority_classification(self):
        self.assertEqual(classify_priority("URGENT: Interview tomorrow", "hr@co.com"), "urgent")
        self.assertEqual(classify_priority("50% off sale — unsubscribe", "deals@shop.com"), "promo")
        self.assertEqual(classify_priority("Please review the PR", "dev@team.io"), "action")
        self.assertEqual(classify_priority("Release notes v2", "info@proj.org"), "fyi")

    def test_extract_body_text_html_fallback(self):
        msg = EmailMessage()
        msg["Subject"] = "Test"
        msg.add_alternative("<html><style>p{}</style><script>evil()</script><p>Hello <b>Biruk</b></p></html>", subtype="html")
        body = _extract_body_text(msg)
        self.assertIn("Hello", body)
        self.assertIn("Biruk", body)
        self.assertNotIn("evil()", body)
        self.assertNotIn("<script>", body)

    def test_draft_first_safety_and_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = CommsDraftStore(Path(tmp) / "drafts.json")
            fake_email = MagicMock(spec=EmailClient)
            no_tg_user = MagicMock(spec=TelegramUserClient, configured=False)
            no_tg_bot = MagicMock(spec=TelegramClient, configured=False)
            no_ig = MagicMock(spec=InstagramClient, configured=False)
            mgr = CommsManager(
                email_client=fake_email,
                draft_store=store,
                telegram_user_client=no_tg_user,
                telegram_client=no_tg_bot,
                instagram_client=no_ig,
            )

            # CRLF subject rejected
            err = mgr.draft_message("email", "alice@example.com", "Hi", subject="Bad\r\nInject")
            self.assertIn("[ERROR]", err)

            # Save email draft
            saved = mgr.draft_message("email", "alice@example.com", "Hello Alice!", subject="Project Update")
            self.assertIn("[DRAFT SAVED — NOT SENT]", saved)
            email_draft = store.list_drafts(channel="email")[0]
            draft_id = email_draft["id"]

            # Refuse to send without confirm=True
            refused = mgr.manage_drafts(action="send", draft_id=draft_id, confirm=False)
            self.assertIn("[CONFIRMATION REQUIRED]", refused)
            fake_email.send_email.assert_not_called()

            # Send with confirm=True
            sent = mgr.manage_drafts(action="send", draft_id=draft_id, confirm=True)
            self.assertIn("[SUCCESS]", sent)
            fake_email.send_email.assert_called_once_with(
                recipient="alice@example.com",
                subject="Project Update",
                body="Hello Alice!",
                cc="",
            )
            self.assertEqual(store.get_draft(draft_id)["status"], "sent")

            # Already-sent guard
            dup = mgr.manage_drafts(action="send", draft_id=draft_id, confirm=True)
            self.assertIn("already sent", dup)

            # DM draft works copy-ready without external transport
            dm_saved = mgr.draft_message("dm", "@friend", "Yo, free tonight?", platform="telegram")
            self.assertIn("DM/telegram", dm_saved)
            dm_id = store.list_drafts(channel="dm")[0]["id"]
            dm_send = mgr.manage_drafts(action="send", draft_id=dm_id, confirm=True)
            self.assertIn("ready to copy", dm_send)

            # Delete draft
            self.assertIn("[SUCCESS]", mgr.manage_drafts(action="delete", draft_id=dm_id))
            self.assertEqual(store.list_drafts(channel="dm"), [])

    def test_triage_inbox_sorting_and_read_email(self):
        fake_client = MagicMock(spec=EmailClient)
        fake_client.list_emails.return_value = [
            {"uid": "10", "from": "news@x.com", "subject": "Weekly digest unsubscribe", "date": "Mon", "unread": True, "priority": "promo"},
            {"uid": "12", "from": "hr@co.com", "subject": "Urgent: Interview slot", "date": "Tue", "unread": True, "priority": "urgent"},
        ]
        fake_client.read_email.return_value = {
            "uid": "12",
            "from": "hr@co.com",
            "to": "biruk@example.com",
            "subject": "Urgent: Interview slot",
            "date": "Tue",
            "body": "Can we meet tomorrow?",
        }
        with tempfile.TemporaryDirectory() as tmp:
            mgr = CommsManager(email_client=fake_client, draft_store=CommsDraftStore(Path(tmp) / "d.json"))
            out = mgr.triage_inbox(limit=5, unread_only=True)
            self.assertLess(out.index("UID 12"), out.index("UID 10"))
            body = mgr.read_email("12")
            self.assertIn("Can we meet tomorrow?", body)

    def test_smtp_send_email_ssl_and_unconfigured_error(self):
        client = EmailClient(address="", password="")
        with self.assertRaises(RuntimeError):
            client.list_emails()

        client_ok = EmailClient(address="me@gmail.com", password="app-password", smtp_port=465)
        mock_smtp = MagicMock()
        mock_smtp.__enter__.return_value = mock_smtp
        with patch("core.comms.smtplib.SMTP_SSL", return_value=mock_smtp):
            client_ok.send_email("you@example.com", "Hello", "Test body", cc="cc@example.com")
        mock_smtp.login.assert_called_once_with("me@gmail.com", "app-password")
        mock_smtp.send_message.assert_called_once()

    def test_telegram_and_instagram_clients_and_confirmed_send(self):
        # Telegram getUpdates + allowed_chats filter + token masking
        tg_get = MagicMock()
        tg_get.status_code = 200
        tg_get.json.return_value = {
            "ok": True,
            "result": [
                {"update_id": 1, "message": {"message_id": 11, "chat": {"id": 999}, "from": {"username": "stranger"}, "text": "spam"}},
                {"update_id": 2, "message": {"message_id": 12, "chat": {"id": 123}, "from": {"username": "biruk"}, "text": "ping"}},
            ],
        }
        tg_post = MagicMock()
        tg_post.status_code = 200
        tg_post.json.return_value = {"ok": True, "result": {"message_id": 13}}

        tg = TelegramClient(bot_token="123456:SECRET_TG_TOKEN", allowed_chats="123")
        with patch("core.comms.requests.get", return_value=tg_get), patch("core.comms.requests.post", return_value=tg_post):
            msgs = tg.list_messages(limit=5)
            self.assertEqual(len(msgs), 1)
            self.assertEqual(msgs[0]["chat_id"], "123")
            with self.assertRaises(ValueError):
                tg.send_message("999", "blocked")
            tg.send_message("123", "pong")

        # Token masked in error text
        with patch("core.comms.requests.get", side_effect=RuntimeError("boom 123456:SECRET_TG_TOKEN")):
            with self.assertRaises(RuntimeError) as ctx:
                tg.list_messages()
            self.assertNotIn("SECRET_TG_TOKEN", str(ctx.exception))

        # Instagram Graph API conversations + Bearer header + send
        ig_get = MagicMock()
        ig_get.status_code = 200
        ig_get.json.return_value = {
            "data": [{
                "id": "conv_1",
                "updated_time": "2026-12-25T10:00:00Z",
                "participants": {"data": [{"id": "me_id", "username": "ezan"}, {"id": "user_77", "username": "alex"}]},
                "messages": {"data": [{"id": "m1", "message": "Hey, collab?", "from": {"id": "user_77", "username": "alex"}, "created_time": "2026-12-25T10:00:00Z"}]},
            }]
        }
        ig_post = MagicMock()
        ig_post.status_code = 200
        ig_post.json.return_value = {"message_id": "m2"}

        ig = InstagramClient(access_token="IG_SECRET_TOK", ig_user_id="me_id")
        with patch("core.comms.requests.get", return_value=ig_get) as mock_get, patch("core.comms.requests.post", return_value=ig_post):
            ig_msgs = ig.list_messages(limit=5)
            self.assertEqual(ig_msgs[0]["chat_id"], "user_77")
            self.assertEqual(ig_msgs[0]["from"], "@alex")
            self.assertEqual(mock_get.call_args.kwargs["headers"]["Authorization"], "Bearer IG_SECRET_TOK")
            ig.send_message("user_77", "Sure!")

        # Draft-first confirmed send through CommsManager for both Telegram & Instagram
        with tempfile.TemporaryDirectory() as tmp:
            store = CommsDraftStore(Path(tmp) / "d.json")
            tg_mock = MagicMock(spec=TelegramClient, configured=True)
            ig_mock = MagicMock(spec=InstagramClient, configured=True)
            tg_mock.list_messages.return_value = [{"platform": "telegram", "id": "12", "chat_id": "123", "from": "@biruk", "text": "ping", "date": "1"}]
            ig_mock.list_messages.return_value = [{"platform": "instagram", "id": "m1", "chat_id": "user_77", "from": "@alex", "text": "Hey?", "date": "1"}]
            no_tg_user = MagicMock(spec=TelegramUserClient, configured=False)
            mgr = CommsManager(draft_store=store, telegram_client=tg_mock, instagram_client=ig_mock, telegram_user_client=no_tg_user)

            triage = mgr.triage_dms(platform="all")
            self.assertIn("[TELEGRAM]", triage)
            self.assertIn("[INSTAGRAM]", triage)

            mgr.draft_message("dm", "123", "pong", platform="telegram")
            tg_id = store.list_drafts(channel="dm")[0]["id"]
            self.assertIn("[CONFIRMATION REQUIRED]", mgr.manage_drafts("send", tg_id, confirm=False))
            tg_mock.send_message.assert_not_called()
            self.assertIn("Sent Telegram DM draft", mgr.manage_drafts("send", tg_id, confirm=True))
            tg_mock.send_message.assert_called_once_with("123", "pong")

            mgr.draft_message("dm", "user_77", "Let's talk!", platform="instagram")
            ig_id = store.list_drafts(channel="dm")[0]["id"]
            self.assertIn("Sent Instagram DM draft", mgr.manage_drafts("send", ig_id, confirm=True))
            ig_mock.send_message.assert_called_once_with("user_77", "Let's talk!")

    def test_telegram_user_preferred_over_bot(self):
        with tempfile.TemporaryDirectory() as tmp:
            sess = Path(tmp) / "telegram_user.session"
            user_cli = TelegramUserClient(api_id=12345, api_hash="HASH_SECRET", session_path=sess)
            self.assertFalse(user_cli.configured)
            sess.write_bytes(b"fake-session")
            self.assertTrue(user_cli.configured)

            user_mock = MagicMock(spec=TelegramUserClient, configured=True)
            user_mock.list_messages.return_value = [
                {"platform": "telegram", "id": "5", "chat_id": "@abel", "from": "@abel", "text": "Hey bro", "unread": 2, "date": ""}
            ]
            bot_mock = MagicMock(spec=TelegramClient, configured=True)
            store = CommsDraftStore(Path(tmp) / "d.json")
            mgr = CommsManager(draft_store=store, telegram_client=bot_mock, telegram_user_client=user_mock)

            out = mgr.triage_dms(platform="telegram")
            self.assertIn("2 unread", out)
            self.assertIn("@abel", out)
            user_mock.list_messages.assert_called_once()
            bot_mock.list_messages.assert_not_called()

            mgr.draft_message("dm", "@abel", "Coming soon!", platform="telegram")
            drf_id = store.list_drafts(channel="dm")[0]["id"]
            self.assertIn("[CONFIRMATION REQUIRED]", mgr.manage_drafts("send", drf_id, confirm=False))
            user_mock.send_message.assert_not_called()
            self.assertIn("Sent Telegram DM draft", mgr.manage_drafts("send", drf_id, confirm=True))
            user_mock.send_message.assert_called_once_with("@abel", "Coming soon!")
            bot_mock.send_message.assert_not_called()

    def test_tools_dispatch_comms(self):
        tools = JarvisTools()
        with tempfile.TemporaryDirectory() as tmp:
            fake_email = MagicMock(spec=EmailClient)
            fake_email.list_emails.return_value = []
            tools._comms = CommsManager(
                email_client=fake_email,
                draft_store=CommsDraftStore(Path(tmp) / "d.json"),
                telegram_user_client=MagicMock(spec=TelegramUserClient, configured=False),
                telegram_client=TelegramClient(bot_token=""),
                instagram_client=InstagramClient(access_token="", ig_user_id=""),
            )
            self.assertIn("No matching emails", tools.execute("triage_inbox", {"unread_only": True}))
            self.assertIn("Not configured", tools.execute("triage_dms", {"platform": "all"}))
            self.assertIn("[DRAFT SAVED", tools.execute("draft_message", {"channel": "dm", "recipient": "@biruk", "body": "Reminder note"}))
            self.assertIn("Pending Drafts", tools.execute("manage_drafts", {"action": "list"}))


if __name__ == "__main__":
    unittest.main()
