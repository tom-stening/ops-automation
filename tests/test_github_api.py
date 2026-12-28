from __future__ import annotations

import http.client
import io
import json
import subprocess
import unittest
import urllib.error
from unittest import mock

from tests.helpers import load_script

g = load_script("github_api")


class Resp(io.BytesIO):
    def __init__(self, body: bytes, link: str = "") -> None:
        super().__init__(body)
        self.headers = {"Link": link}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FindTokenTests(unittest.TestCase):
    def test_env_order(self) -> None:
        with mock.patch.dict("os.environ", {"GH_TOKEN": "a", "GITHUB_TOKEN": "b"}):
            self.assertEqual(g.find_token(), "a")
        with mock.patch.dict("os.environ", {"GH_TOKEN": "", "GITHUB_TOKEN": "b"}):
            self.assertEqual(g.find_token(), "b")

    def test_gh_fallback_and_none(self) -> None:
        env = {"GH_TOKEN": "", "GITHUB_TOKEN": ""}
        done = subprocess.CompletedProcess([], 0, stdout="c\n", stderr="")
        with (
            mock.patch.dict("os.environ", env),
            mock.patch.object(g.shutil, "which", return_value="/bin/gh"),
            mock.patch.object(g.subprocess, "run", return_value=done),
        ):
            self.assertEqual(g.find_token(), "c")
        with mock.patch.dict("os.environ", env), mock.patch.object(g.shutil, "which", return_value=None):
            self.assertEqual(g.find_token(), "")


class ApiTests(unittest.TestCase):
    def test_lost_connection_is_a_url_error(self) -> None:
        api = g.Api("https://api.example", "tok")
        for lost in (http.client.IncompleteRead(b"x"), ConnectionResetError("reset"), TimeoutError()):
            resp = Resp(b"")
            with (
                self.subTest(lost=lost),
                mock.patch.object(resp, "read", side_effect=lost),
                mock.patch.object(g.urllib.request, "urlopen", return_value=resp),
                self.assertRaises(urllib.error.URLError),
            ):
                api.get("/x")

    def test_http_error_keeps_its_code(self) -> None:
        missing = urllib.error.HTTPError("https://api.example/x", 404, "Not Found", None, None)
        with (
            mock.patch.object(g.urllib.request, "urlopen", side_effect=missing),
            self.assertRaises(urllib.error.HTTPError) as caught,
        ):
            g.Api("https://api.example", "tok").get("/x")
        self.assertEqual(caught.exception.code, 404)

    def test_headers_paths_pages_and_key(self) -> None:
        seen = []
        pages = {
            "https://api.example/x": (json.dumps({"items": [1]}), '<https://api.example/x2>; rel="next"'),
            "https://api.example/x2": (json.dumps({"items": [2]}), ""),
        }

        def fake(req, timeout):
            seen.append(req)
            body, link = pages[req.full_url]
            return Resp(body.encode(), link)

        api = g.Api("https://api.example/", "tok", "ua-test")
        with mock.patch.object(g.urllib.request, "urlopen", side_effect=fake):
            self.assertEqual(api.get_all("/x", key="items"), [1, 2])
        self.assertEqual(seen[0].get_header("Authorization"), "Bearer tok")
        self.assertEqual(seen[0].get_header("User-agent"), "ua-test")
        self.assertEqual(seen[0].get_header("X-github-api-version"), g.API_VERSION)

    def test_empty_body_is_none_and_put_method(self) -> None:
        methods = []

        def fake(req, timeout):
            methods.append(req.get_method())
            return Resp(b"")

        with mock.patch.object(g.urllib.request, "urlopen", side_effect=fake):
            self.assertIsNone(g.Api("https://api.example", "").get("/y"))
            g.Api("https://api.example", "").put("/z")
        self.assertEqual(methods, ["GET", "PUT"])

    def test_no_token_sends_no_auth_and_refuses_http(self) -> None:
        def fake(req, timeout):
            return Resp(b"[]")

        with mock.patch.object(g.urllib.request, "urlopen", side_effect=fake) as m:
            g.Api("https://api.example", "").get("/y")
        self.assertIsNone(m.call_args.args[0].get_header("Authorization"))
        with self.assertRaises(ValueError):
            g.Api("http://api.example", "").get("/y")

    def test_list_owner_repos_falls_back_to_public_list(self) -> None:
        class Fake(g.Api):
            def request(self, method, url):
                if url.startswith("/user/repos"):
                    return [{"owner": {"login": "someone-else"}, "full_name": "someone-else/a"}], ""
                return [{"owner": {"login": "me"}, "full_name": "me/b"}], ""

        self.assertEqual([r["full_name"] for r in g.list_owner_repos(Fake("https://x", "t"), "me")], ["me/b"])
        self.assertEqual([r["full_name"] for r in g.list_owner_repos(Fake("https://x", ""), "me")], ["me/b"])


if __name__ == "__main__":
    unittest.main()
