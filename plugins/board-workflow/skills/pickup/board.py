#!/usr/bin/env python3
"""
board.py — read and update a GitHub Projects board from a cloud session.

Why it exists: a Claude Code cloud session reaches GitHub through a proxy that
refuses every Projects v2 call, GraphQL and REST alike, whatever token is
supplied. GitHub's own MCP server is a different host
(api.githubcopilot.com) and serves the same board, so this talks to that.

    python3 board.py check                              # can this session use the board?
    python3 board.py add <N> [Field=Value ...]          # put an issue on it, set fields
    python3 board.py set <N> Field=Value [Field=Value]  # change fields, then read them back

    --repo owner/name    the issue's repo, when it isn't this checkout's origin
    --owner / --project  the board, when .claude/pickup.json doesn't name it

There is NO token in this file, in the environment, or in the session. The
cloud environment holds one as a network secret, and the proxy adds it to
requests for this one host on the way out. A 401 means that secret is missing.

On a laptop, `gh` reaches the board directly: keep using it there.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

URL = "https://api.githubcopilot.com/mcp/x/projects"
_PAGE = 50          # the server's maximum page size
_MAX_PAGES = 100    # 5,000 items; past this the paging itself is broken

SETUP_HELP = (
    "GitHub refused the board request: {why}.\n"
    "  A cloud session needs a network secret on its environment:\n"
    "    host api.githubcopilot.com · header Authorization · prefix Bearer\n"
    "    value: a classic GitHub token with the `repo` and `project` scopes\n"
    "  The owner adds it in the environment's settings on claude.ai. Never paste\n"
    "  a token into a chat. If it is there already, the token may have expired.")


class BoardError(RuntimeError):
    pass


def in_cloud():
    """True inside a Claude Code cloud session."""
    return os.environ.get("CLAUDE_CODE_REMOTE", "").lower() == "true"


def _parse(raw, content_type):
    """The server answers in plain JSON or as an event stream; accept both."""
    if not raw.strip():
        return {}
    if "text/event-stream" not in (content_type or ""):
        return json.loads(raw)
    for block in re.split(r"\r?\n\r?\n", raw):
        data = "\n".join(line[5:].strip() for line in block.splitlines()
                         if line.startswith("data:"))
        if data:
            msg = json.loads(data)
            if "result" in msg or "error" in msg:   # skip notifications
                return msg
    raise BoardError("the board server sent no answer")


class Client:
    def __init__(self, owner, project):
        self.owner, self.project = owner, int(project)
        self._session = None
        self._started = False
        self._owner_type = None

    def _post(self, payload):
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self._session:
            headers["Mcp-Session-Id"] = self._session
        req = urllib.request.Request(URL, json.dumps(payload).encode(), headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                self._session = r.headers.get("Mcp-Session-Id") or self._session
                return _parse(r.read().decode(), r.headers.get("Content-Type"))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise BoardError(SETUP_HELP.format(why=f"HTTP {e.code}")) from None
            raise

    def _call(self, tool, args):
        if not self._started:
            self._post({"jsonrpc": "2.0", "id": 0, "method": "initialize",
                        "params": {"protocolVersion": "2025-06-18",
                                   "capabilities": {},
                                   "clientInfo": {"name": "board-workflow",
                                                  "version": "1"}}})
            self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self._started = True
        msg = self._post({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": tool, "arguments": args}})
        if msg.get("error"):
            raise BoardError(msg["error"].get("message", "board server error"))
        result = msg.get("result") or {}
        text = "\n".join(c.get("text", "") for c in result.get("content") or [])
        if result.get("isError"):
            raise BoardError(text or "board server error")
        return json.loads(text)

    def _board(self, tool, method, **args):
        """One call about this board, as a user's board or an organization's."""
        for kind in ([self._owner_type] if self._owner_type else ["user", "org"]):
            try:
                out = self._call(tool, dict(args, method=method, owner=self.owner,
                                            owner_type=kind,
                                            project_number=self.project))
            except BoardError as e:
                # Only a "no such board" answer means it may belong to an org.
                # Retrying any other failure would hide the real reason.
                if (not self._owner_type and kind == "user"
                        and re.search(r"404|not found|could not resolve", str(e), re.I)):
                    continue
                raise
            self._owner_type = kind
            return out

    def _pages(self, method, key, **args):
        """Every row of a list, or an exception. Never a partial list: a board
        read that quietly stops early drops issues from the walk."""
        out, after = [], None
        for _ in range(_MAX_PAGES):
            page = dict(args, perPage=_PAGE)
            if after:
                page["after"] = after
            for attempt in range(3):        # reads only; a write is never retried
                try:
                    d = self._board("projects_list", method, **page)
                    break
                except (urllib.error.URLError, TimeoutError):
                    if attempt == 2:
                        raise
                    time.sleep(2 ** attempt)
            out += d[key]
            info = d["pageInfo"]
            if not info["hasNextPage"]:
                return out
            if not info.get("nextCursor") or info["nextCursor"] == after:
                raise BoardError("the board list said there is more, then gave no next page")
            after = info["nextCursor"]
        raise BoardError(f"the board list did not end after {_MAX_PAGES} pages")

    def fields(self):
        return self._pages("list_project_fields", "fields")

    def items(self, field_ids, query=""):
        args = {"fields": [str(i) for i in field_ids]}
        if query:
            args["query"] = query
        return self._pages("list_project_items", "items", **args)

    def add(self, repo, number):
        o, r = repo.split("/")
        return self._board("projects_write", "add_project_item", item_type="issue",
                           item_owner=o, item_repo=r, issue_number=int(number))

    def set_field(self, repo, number, name, value):
        o, r = repo.split("/")
        return self._board("projects_write", "update_project_item",
                           item_owner=o, item_repo=r, issue_number=int(number),
                           updated_field={"name": name, "value": value})

    def read(self, repo, number, item_id, names):
        """{field name: value} for one issue, read fresh from the board."""
        if item_id:
            d = self._board("projects_get", "get_project_item",
                            item_id=item_id, field_names=names)
        else:
            ids = [f["id"] for f in self.fields() if f.get("name") in names]
            d = next((i for i in self.items(ids)
                      if (i.get("content") or {}).get("number") == int(number)
                      and (i["content"].get("repository") or "").lower() == repo.lower()),
                     None)
            if d is None:
                raise BoardError(f"#{number} is not on the board")
        return {f["name"]: scalar(f.get("value")) for f in d.get("fields") or []}


def scalar(v):
    """A field value as plain text or a number."""
    while isinstance(v, dict):
        v = v.get("name", v.get("raw"))
    return v


def same(want, got):
    try:
        return float(want) == float(got)
    except (TypeError, ValueError):
        return str(want).strip().lower() == str(got).strip().lower()


def typed(name, value, fields):
    """Match `name` to a real field and give the value the type it expects.
    A typo fails here, before anything is written."""
    f = next((f for f in fields if f.get("name", "").lower() == name.lower()), None)
    if f is None:
        raise BoardError(f"no field called '{name}'. The board has: "
                         + ", ".join(sorted(f["name"] for f in fields if f.get("name"))))
    if str(f.get("data_type", "")).lower() == "number":
        try:
            return f["name"], float(value)
        except ValueError:
            raise BoardError(f"{f['name']} takes a number, not '{value}'") from None
    options = [scalar(o) for o in f.get("options") or []]
    if options:
        match = next((o for o in options if str(o).lower() == value.lower()), None)
        if match is None:
            raise BoardError(f"{f['name']} has no option '{value}'. It has: "
                             + ", ".join(map(str, options)))
        value = match
    return f["name"], value


def apply(client, repo, number, pairs, add=False):
    """Add and/or set, then read every field back. Returns {field: value}."""
    changes = []
    if pairs:
        fields = client.fields()
        changes = [typed(n, v, fields) for n, v in pairs]
    item_id = client.add(repo, number).get("item_id") if add else None
    for name, value in changes:
        out = client.set_field(repo, number, name, value)
        if isinstance(out.get("id"), int):
            item_id = out["id"]
    if not changes:
        return {}
    got = client.read(repo, number, item_id, [n for n, _ in changes])
    bad = [f"{n} should be {v}, the board says {got.get(n)}"
           for n, v in changes if not same(v, got.get(n))]
    if bad:
        raise BoardError(f"#{number}: the change did not land. " + "; ".join(bad))
    return {n: got[n] for n, _ in changes}


def _flag(argv, name):
    if name not in argv:
        return None
    i = argv.index(name)
    if i + 1 >= len(argv):
        raise BoardError(f"{name} needs a value")
    value = argv[i + 1]
    del argv[i:i + 2]
    return value


def _git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True).stdout.strip()


def _coordinates(argv):
    owner = _flag(argv, "--owner") or os.environ.get("PICKUP_OWNER")
    project = _flag(argv, "--project") or os.environ.get("PICKUP_PROJECT")
    if not (owner and project):
        root = _git("rev-parse", "--show-toplevel") or os.getcwd()
        try:
            with open(os.path.join(root, ".claude", "pickup.json"), encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            cfg = {}
        owner, project = owner or cfg.get("owner"), project or cfg.get("project")
    if not (owner and project):
        raise BoardError("which board? Pass --owner <owner> --project <n>, or add "
                         ".claude/pickup.json {\"owner\":\"<owner>\",\"project\":<n>}")
    return owner, project


def _origin():
    m = re.search(r"[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$",
                  _git("remote", "get-url", "origin"))
    if not m:
        raise BoardError("which repo? Pass --repo owner/name")
    return m.group(1)


def main(argv):
    argv = list(argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return
    if not in_cloud():
        raise BoardError("board.py is for cloud sessions. On a laptop use `gh project`.")
    owner, project = _coordinates(argv)
    repo = _flag(argv, "--repo")
    cmd, args = argv[0], argv[1:]
    client = Client(owner, project)

    if cmd == "check" and not args:
        names = [f["name"] for f in client.fields() if f.get("name")]
        print(f"The board works from here: {owner} #{project}, {len(names)} fields.")
        return

    pairs = [tuple(p.strip() for p in a.split("=", 1)) for a in args[1:] if "=" in a]
    if (cmd not in ("add", "set") or not args or not args[0].lstrip("#").isdigit()
            or len(pairs) != len(args) - 1 or (cmd == "set" and not pairs)
            or not all(n and v for n, v in pairs)):
        raise BoardError("usage: board.py check | add <N> [Field=Value ...] | "
                         "set <N> Field=Value [Field=Value ...]")
    n = args[0].lstrip("#")
    done = apply(client, repo or _origin(), n, pairs, add=cmd == "add")
    print(f"#{n} " + ("is on the board" if cmd == "add" else "updated")
          + "".join(f" · {k}: {v}" for k, v in done.items()))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (BoardError, urllib.error.URLError, TimeoutError) as e:
        sys.exit(f"ERROR: {e}")
