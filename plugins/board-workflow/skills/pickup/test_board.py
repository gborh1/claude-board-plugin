#!/usr/bin/env python3
"""Tests for board.py, against a fake of GitHub's MCP server.

    python3 -m unittest test_board -v

The fake speaks the real wire format over a real local socket, so the request
headers, the session id and both answer formats are exercised, not assumed.
"""
import contextlib
import http.server
import io
import json
import os
import threading
import unittest
from unittest import mock

import board
from test_resolve_next import RN

FIELDS = [
    {"id": 1, "name": "Title", "data_type": "title"},
    {"id": 2, "name": "Status", "data_type": "single_select",
     "options": [{"id": "a", "name": {"raw": "Todo", "html": "Todo"}},
                 {"id": "b", "name": {"raw": "In Progress", "html": "In Progress"}}]},
    {"id": 3, "name": "Epic Rank", "data_type": "number"},
    {"id": 4, "name": "Assignees", "data_type": "assignees"},
]


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        s = self.server
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        s.requests.append((req, dict(self.headers)))
        if s.status != 200:
            return self.answer(b"no", s.status)
        if req["method"] == "initialize":
            return self.answer(json.dumps({"id": 0, "result": {}}).encode(), session="S1")
        if "id" not in req:
            return self.answer(b"", 202)
        a = req["params"]["arguments"]
        error, out = s.tool(req["params"]["name"], a)
        msg = {"jsonrpc": "2.0", "id": 1,
               "result": {"isError": error,
                          "content": [{"type": "text",
                                       "text": out if error else json.dumps(out)}]}}
        if s.sse:
            note = json.dumps({"method": "notifications/message"})
            return self.answer(f"data: {note}\n\nevent: message\ndata: {json.dumps(msg)}\n\n"
                               .encode(), kind="text/event-stream")
        self.answer(json.dumps(msg).encode())

    def answer(self, body, status=200, kind="application/json", session=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        if session:
            self.send_header("Mcp-Session-Id", session)
        self.end_headers()
        self.wfile.write(body)


class Server(http.server.ThreadingHTTPServer):
    """A tiny board. `values` is {issue: {field: value}}."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Fake)
        self.requests, self.status, self.sse = [], 200, False
        self.kind, self.drop_writes, self.broken_paging = "user", False, False
        self.values = {n: {"Title": f"T{n}", "Status": "Todo"} for n in range(1, 121)}

    def row(self, n):
        return {"id": 1000 + n, "node_id": f"PVTI_{n}", "content_type": "Issue",
                "content": {"number": n, "title": f"T{n}", "repository": "o/r"},
                "fields": [{"id": f["id"], "name": f["name"],
                            "value": {"id": "x", "name": self.values[n][f["name"]]}
                            if f["data_type"] == "single_select"
                            else self.values[n][f["name"]]}
                           for f in FIELDS if f["name"] in self.values[n]]}

    def tool(self, name, a):
        if a["owner_type"] != self.kind:
            return True, "failed: 404 Not Found"
        m = a["method"]
        if m == "list_project_fields":
            return False, {"fields": FIELDS, "pageInfo": {"hasNextPage": False}}
        if m == "list_project_items":
            start, size = int(a.get("after") or 0), a["perPage"]
            ns = sorted(self.values)
            more = start + size < len(ns)
            info = {"hasNextPage": more}
            if more and not self.broken_paging:
                info["nextCursor"] = str(start + size)
            return False, {"items": [self.row(n) for n in ns[start:start + size]],
                           "pageInfo": info}
        if m == "get_project_item":
            return False, self.row(a["item_id"] - 1000)
        n = a["issue_number"]
        if m == "add_project_item":
            self.values.setdefault(n, {"Title": f"T{n}"})
            return False, {"id": f"PVTI_{n}", "item_id": 1000 + n}
        if not self.drop_writes:
            f = a["updated_field"]
            self.values[n][f["name"]] = f["value"]
        return False, {"id": 1000 + n}


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.s = Server()
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        for p in (mock.patch.object(board, "URL", f"http://127.0.0.1:{self.s.server_port}/"),
                  mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true",
                                               "no_proxy": "127.0.0.1"})):
            p.start()
            self.addCleanup(p.stop)

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            board.main([*args, "--owner", "me", "--project", "1", "--repo", "o/r"])
        return out.getvalue()

    def writes(self):
        return [r["params"]["arguments"] for r, _ in self.s.requests
                if (r.get("params") or {}).get("name") == "projects_write"]

    def test_reads_every_page_in_both_answer_formats(self):
        for sse in (False, True):
            with self.subTest(sse=sse):
                self.s.sse = sse
                rows = board.Client("me", 1).items([2])
                self.assertEqual([r["content"]["number"] for r in rows], list(range(1, 121)))

    def test_paging_that_breaks_is_an_error_not_a_short_board(self):
        self.s.broken_paging = True
        with self.assertRaisesRegex(board.BoardError, "no next page"):
            board.Client("me", 1).items([2])

    def test_keeps_the_session_and_sends_no_token(self):
        board.Client("me", 1).fields()
        headers = [{k.lower(): v for k, v in h.items()} for _, h in self.s.requests]
        self.assertEqual(headers[-1]["mcp-session-id"], "S1")
        self.assertFalse(any("authorization" in h for h in headers))

    def test_finds_an_organization_board(self):
        self.s.kind = "org"
        self.assertEqual(len(board.Client("me", 1).fields()), 4)

    def test_missing_secret_says_how_to_fix_it(self):
        self.s.status = 401
        with self.assertRaisesRegex(board.BoardError, "network secret"):
            board.Client("me", 1).fields()

    def test_set_writes_and_reads_back(self):
        out = self.cli("set", "7", "status=in progress", "Epic Rank=25")
        self.assertEqual(self.s.values[7]["Status"], "In Progress")
        self.assertEqual(self.s.values[7]["Epic Rank"], 25)
        self.assertIn("Status: In Progress", out)

    def test_a_write_that_did_not_land_is_an_error(self):
        self.s.drop_writes = True
        with self.assertRaisesRegex(board.BoardError, "did not land"):
            self.cli("set", "7", "Status=In Progress")

    def test_a_typo_writes_nothing_at_all(self):
        for bad in ("Statsu=Todo", "Status=Doing", "Epic Rank=high"):
            with self.subTest(bad), self.assertRaises(board.BoardError):
                self.cli("set", "7", "Status=In Progress", bad)
        self.assertEqual(self.writes(), [])

    def test_add_then_set(self):
        self.assertIn("is on the board", self.cli("add", "500", "Status=Todo"))
        self.assertEqual(self.s.values[500]["Status"], "Todo")

    def test_stays_off_a_laptop(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": ""}), \
                self.assertRaisesRegex(board.BoardError, "laptop"):
            self.cli("check")

    def test_the_resolver_reads_the_same_rows_through_it(self):
        self.s.values[3]["Epic Rank"] = 25
        saved = []
        with mock.patch.object(RN, "_cache_write", lambda k, v: saved.append(k)), \
                mock.patch.object(RN, "sh", side_effect=AssertionError("used gh")):
            rows = RN.load_board()
        self.assertEqual(len(rows), 120)
        row = rows[2]
        self.assertEqual((row["id"], row["status"], row["epic Rank"], row["content"]["number"]),
                         ("PVTI_3", "Todo", 25.0, 3))
        self.assertEqual(RN.repo_slug(row["repository"]), "o/r")

    def test_the_resolver_shows_the_missing_secret(self):
        self.s.status = 401
        with mock.patch.object(RN, "_cache_read", lambda k: (None, None)), \
                self.assertRaisesRegex(SystemExit, "network secret"):
            RN.load_board()


if __name__ == "__main__":
    unittest.main()
