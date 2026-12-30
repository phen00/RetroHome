"""RetroHome accounts against the real reference server (server/retrohome_server.py), on this machine."""
import importlib.util
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from retrohome.accounts import AccountError, OnlineClient


@pytest.fixture
def server(tmp_path):
    spec = importlib.util.spec_from_file_location("rh_server", Path(__file__).parents[1] / "server/retrohome_server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.Handler.store = mod.Store(str(tmp_path / "s.db"))
    mod.Handler.log_message = lambda *a: None
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), mod.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    httpd.store, httpd.url = mod.Handler.store, f"http://127.0.0.1:{httpd.server_port}"
    yield httpd
    httpd.shutdown()


def expire_in(server, days):
    with server.store.db() as c:
        c.execute("UPDATE sessions SET expires=?", (time.time() + days * 86400,))


def days_left(server):
    return (server.store.db().execute("SELECT expires FROM sessions").fetchone()[0] - time.time()) / 86400


def test_register_sign_in_and_sync(server):
    a = OnlineClient(server.url)
    a.register("sam@example.com", "correct horse", "Sam")
    a.put_library({"favourites": ["x"], "history": {}, "fav_events": {}})
    a.push_stats({"level": 5, "xp": 100})
    b = OnlineClient(server.url)
    assert b.login("SAM@example.com", "correct horse")["user"]["display_name"] == "Sam"
    assert b.get_library()["favourites"] == ["x"]
    with pytest.raises(AccountError, match="already"):
        a.register("sam@example.com", "another one", "Sam")
    b.logout()
    with pytest.raises(AccountError):
        b.get_library()


def test_wrong_password_is_not_a_sign_out(server):
    OnlineClient(server.url).register("sam@example.com", "correct horse")
    with pytest.raises(AccountError) as e:
        OnlineClient(server.url).login("sam@example.com", "nope nope")
    assert not e.value.signed_out


def test_sessions_in_use_are_renewed(server):
    c = OnlineClient(server.url)
    c.register("sam@example.com", "correct horse")
    expire_in(server, 3)
    c.get_library()
    assert days_left(server) > 80


def test_app_syncs_and_says_when_the_session_has_ended(server, make_app, roms, monkeypatch):
    monkeypatch.setenv("RETROHOME_SERVER", server.url)
    d = make_app(roms, signed_in=True)
    assert d.screen == "OnlineSignIn"               # asked once
    top = d.app.top
    top.email, top.password = "sam@example.com", "correct horse"
    top._go(True)
    d.settle(until=lambda: d.app.online_status == "Synced")
    d.app.stack = d.app.stack[:1]
    d.press("x")                                    # a favourite...
    d.app.sync_online()
    d.settle()
    other = OnlineClient(server.url)
    other.login("sam@example.com", "correct horse")
    assert other.get_library()["favourites"]        # ...is there on another device
    expire_in(server, -1)
    d.app.sync_online()
    d.settle(until=lambda: d.app.online is None)
    assert any("sign in again" in t[0] for t in d.app.toasts)
    remote = d.app.config["remote"]
    assert not remote["token"] and remote["email"] == "sam@example.com"
    from retrohome.ui.screens.users import OnlineSignIn
    assert OnlineSignIn(d.app, attach=d.app.config.active_id).email == "sam@example.com"
