from __future__ import annotations

import contextlib
import io
import unittest
import urllib.error
from unittest import mock

from tests.helpers import load_script

m = load_script("notify_failure")

RUN = "https://github.com/u/app/actions/runs/123"
TOPIC = "ops-test-topic_1"


class MessageTests(unittest.TestCase):
    def test_auto_links_only_public(self) -> None:
        pub = m.build_message("auto", "u/app", "Ops", RUN, "public")
        self.assertEqual((pub["title"], pub["click"]), ("Failed: u/app", RUN))
        self.assertEqual(pub["body"], "Ops failed in u/app.")
        for vis in ("private", "internal", ""):
            msg = m.build_message("auto", "u/app", "Ops", RUN, vis)
            self.assertEqual((msg["body"], msg["click"]), (m.MINIMAL, ""), vis)
            self.assertNotIn("u/app", msg["title"])

    def test_link_never_for_known_private(self) -> None:
        self.assertEqual(m.build_message("link", "u/app", "Ops", RUN, "private")["body"], m.MINIMAL)
        self.assertEqual(m.build_message("link", "u/app", "Ops", RUN, "")["click"], RUN)

    def test_text_is_cleaned_and_bad_links_dropped(self) -> None:
        msg = m.build_message("link", "u/app", "Ops\r\nX-Evil: 1 <b>", "https://evil.example/x", "public")
        self.assertNotIn("\n", msg["body"])
        self.assertNotIn("<", msg["body"])
        self.assertEqual(msg["click"], "")


class MainTests(unittest.TestCase):
    def run_main(self, env: dict[str, str], *args: str) -> tuple[int, str, list]:
        sent: list = []

        def fake(req, timeout):
            sent.append(req)
            return contextlib.nullcontext(io.BytesIO(b"{}"))

        out, err = io.StringIO(), io.StringIO()
        with (
            mock.patch.dict("os.environ", env, clear=True),
            mock.patch.object(m.urllib.request, "urlopen", side_effect=fake),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = m.main(list(args))
        return code, out.getvalue() + err.getvalue(), sent

    def test_off_by_default(self) -> None:
        code, out, sent = self.run_main({"NTFY_TOPIC": TOPIC}, "--repo", "u/app")
        self.assertEqual((code, sent), (0, []))
        self.assertIn("switched off", out)

    def test_on_without_topic_sends_nothing(self) -> None:
        code, out, sent = self.run_main({}, "--enabled", "true")
        self.assertEqual((code, sent), (0, []))
        self.assertIn("NTFY_TOPIC is empty", out)

    def test_sends_minimal_alert_and_hides_topic(self) -> None:
        env = {"NTFY_TOPIC": TOPIC, "OPS_NOTIFY_ENABLED": "true"}
        code, out, sent = self.run_main(env, "--repo", "u/secret", "--workflow", "Ops", "--run-url", RUN)
        self.assertEqual(code, 0)
        (req,) = sent
        self.assertEqual(req.full_url, f"https://ntfy.sh/{TOPIC}")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.data, m.MINIMAL.encode())
        self.assertNotIn("u/secret", req.get_header("Title"))
        self.assertIsNone(req.get_header("Click"))
        self.assertIsNone(req.get_header("Authorization"))
        self.assertNotIn(TOPIC, out)

    def test_public_link_and_token(self) -> None:
        env = {"NTFY_TOPIC": TOPIC, "NTFY_TOKEN": "tk", "NTFY_SERVER": "https://ntfy.example.test/"}
        args = ("--enabled", "yes", "--repo", "u/app", "--workflow", "Ops", "--run-url", RUN)
        code, _, sent = self.run_main(env, *args, "--visibility", "public")
        self.assertEqual(code, 0)
        (req,) = sent
        self.assertEqual(req.full_url, f"https://ntfy.example.test/{TOPIC}")
        self.assertEqual(req.get_header("Click"), RUN)
        self.assertEqual(req.get_header("Authorization"), "Bearer tk")

    def test_rejects_bad_topic_and_plain_http(self) -> None:
        code, _, sent = self.run_main({"NTFY_TOPIC": "a/b?c"}, "--enabled", "true")
        self.assertEqual((code, sent), (2, []))
        env = {"NTFY_TOPIC": TOPIC, "NTFY_SERVER": "http://ntfy.example.test"}
        code, _, sent = self.run_main(env, "--enabled", "true")
        self.assertEqual((code, sent), (2, []))

    def test_send_failure_exit_1(self) -> None:
        def boom(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)  # type: ignore[arg-type]

        out = io.StringIO()
        with (
            mock.patch.dict("os.environ", {"NTFY_TOPIC": TOPIC}, clear=True),
            mock.patch.object(m.urllib.request, "urlopen", side_effect=boom),
            contextlib.redirect_stderr(out),
        ):
            code = m.main(["--enabled", "true"])
        self.assertEqual(code, 1)
        self.assertIn("HTTP 429", out.getvalue())
        self.assertNotIn(TOPIC, out.getvalue())


if __name__ == "__main__":
    unittest.main()
