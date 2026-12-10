import pytest

from app import config, emailer
from tests.conftest import make_deal, make_listing


def test_html_escapes_scraped_content():
    listing = make_listing(title="<script>alert(1)</script>")
    html = emailer.build_html([(listing, make_deal(reason="<b>x</b>"))])
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert "<b>x</b>" not in html


def test_html_contains_key_info():
    html = emailer.build_html([(make_listing(price=5000, kms=20000), make_deal(score=88))])
    assert "5.000 €" in html and "20.000 km" in html and "88/100" in html and "olx.pt" in html


def test_send_requires_smtp_config(monkeypatch):
    monkeypatch.setattr(config, "SMTP_USER", "")
    with pytest.raises(RuntimeError):
        emailer.send_deals_email("a@b.pt", [(make_listing(), make_deal())])


def test_send_uses_smtp(monkeypatch):
    monkeypatch.setattr(config, "SMTP_USER", "me@x.pt")
    monkeypatch.setattr(config, "SMTP_PASSWORD", "pw")
    monkeypatch.setattr(config, "SMTP_FROM", "me@x.pt")
    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None): sent["host"] = host
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def has_extn(self, name): return True
        def starttls(self): sent["tls"] = True
        def login(self, u, p): sent["login"] = (u, p)
        def send_message(self, msg): sent["to"] = msg["To"]; sent["subject"] = msg["Subject"]

    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)
    emailer.send_deals_email("dest@x.pt", [(make_listing(), make_deal())])
    assert sent["to"] == "dest@x.pt" and sent["tls"] and sent["login"] == ("me@x.pt", "pw")
