"""账号密码本（logins.py）：他告诉她的密码存在他的云端数据库，登录时她自己取。"""
from yuandai import logins


class FakeClient:
    signed_in = True

    def __init__(self):
        self.rows = []
        self.calls = []

    def rpc(self, fn, **args):
        self.calls.append(fn)
        if fn == "pi_login_save":
            self.rows.append(args)
            return {"status": "applied", "seq": len(self.rows)}
        if fn == "pi_login_list":
            latest = {}
            for r in self.rows:
                latest[(r["site"].lower(), r["username"].lower())] = r
            return {"logins": [{"site": r["site"], "username": r["username"], "secret": r["secret"], "note": r["note"]}
                               for r in latest.values() if not r["removed"]]}
        raise AssertionError(fn)


def _tools(client):
    book = logins.LoginBook(lambda: client)
    return book, {t.name: t for t in logins.tools(book)}


def test_she_saves_what_he_says_and_finds_it_when_logging_in():
    c = FakeClient()
    _, t = _tools(c)
    assert "存好了" in t["save_login"].fn(site="https://node.example/admin", password="dawn2867.", note="代理后台管理员")
    out = t["find_login"].fn(site="node.example")
    assert "dawn2867." in out and "代理后台管理员" in out
    assert "dawn2867." in t["find_login"].fn(site="http://www.node.example/admin/")


def test_new_password_wins_and_removed_accounts_disappear():
    c = FakeClient()
    _, t = _tools(c)
    t["save_login"].fn(site="apify.com", username="a@example.com", password="old")
    t["save_login"].fn(site="apify.com", username="a@example.com", password="new")
    out = t["find_login"].fn(site="apify")
    assert "new" in out and "old" not in out
    t["save_login"].fn(site="apify.com", username="a@example.com", removed=True)
    assert "没有" in t["find_login"].fn(site="apify")


def test_reads_are_cached_briefly_and_saving_refreshes():
    c = FakeClient()
    book, t = _tools(c)
    t["find_login"].fn(site="x")
    t["find_login"].fn(site="y")
    assert c.calls.count("pi_login_list") == 1
    t["save_login"].fn(site="x.com", password="p")
    assert "x.com" in t["find_login"].fn(site="x.com")
    assert c.calls.count("pi_login_list") == 2


def test_not_signed_in_says_so_instead_of_keeping_it_locally():
    c = FakeClient()
    c.signed_in = False
    _, t = _tools(c)
    assert t["save_login"].fn(site="a.com", password="p").startswith("错误：云端数据库没登录")
    assert c.rows == []
    _, t = _tools(None)
    assert t["find_login"].fn(site="a").startswith("错误")
