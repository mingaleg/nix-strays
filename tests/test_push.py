import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from nix_strays import db, push


@pytest.fixture
def usage(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "configured", lambda: ["vim"])
    path = str(tmp_path / "usage.db")
    d = db.Db(path)
    d.record("nix-shell", "dig", "user", "request")
    d.record("nix-shell", "dig", "user", "use")
    d.alias("dig", "bind")
    d.alias("dig", "bind")
    return path


def serve(status):
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(status)
            self.end_headers()

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}", got


def test_push(usage):
    url, got = serve(200)
    assert push.push(usage, url) == 0
    [(path, body)] = got
    assert path == "/api/push"
    assert body["configured"] == ["vim"] and body["names"] == {"dig": ["bind"]}
    [row] = body["usage"]
    assert (row["package"], row["requests"], row["uses"]) == ("dig", 1, 1)


@pytest.mark.parametrize("status", [502, 503, 504])
def test_collector_down_behind_a_proxy_is_not_an_error(usage, status):
    url, _ = serve(status)
    assert push.push(usage, url) == 0


def test_refused_is_an_error_but_unreachable_is_not(usage):
    url, _ = serve(403)
    assert push.push(usage, url) == 1
    assert push.push(usage, "http://127.0.0.1:1") == 0


def test_configured_descends_into_home_manager(monkeypatch):
    s = "/nix/store/" + "a" * 32 + "-"
    tree = {"SYS": [s + "vim-9.1", s + "curl-8.1-bin"], "USER": [s + "home-manager-path"], s + "home-manager-path": [s + "feh-3.12"]}
    monkeypatch.setattr(push, "_references", tree.__getitem__)
    monkeypatch.setattr(push.glob, "glob", lambda _: ["USER"])
    monkeypatch.setattr(push.os.path, "realpath", lambda p: "SYS" if p.startswith("/run") else p)
    monkeypatch.setattr(push, "_commands", {"SYS": ["vim", "xxd"], "USER": []}.__getitem__)
    assert push.configured() == ["curl", "feh", "vim", "xxd"]


def test_commands(tmp_path):
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "comma").touch()
    assert push._commands(str(tmp_path)) == ["comma"]
    assert push._commands(str(tmp_path / "nothing")) == []
