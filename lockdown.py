"""Public access switches (temporary lockdown, 2026-12).

While the site runs as a public demo, sign-up, user log-in and paid plans are paused. Nothing is
deleted: accounts, plans, push subscriptions and every MongoDB collection stay exactly as they
are, and admins keep working as before. Turning a switch back on restores the old behaviour with
no code change.

Render environment variables (read on every request; default "off"):

    PUBLIC_SIGNUP  on  -> anyone may register (POST /auth/register)
    PUBLIC_LOGIN   on  -> non-admin accounts may log in and use their session
    BILLING        on  -> plans, access codes and Premium signals for paying users

With all three off only admin accounts (and the owner) can log in, see BUY/SELL, the signal
journal, the War Room or get push alerts. Everyone else sees the public demo: charts, live price,
trend, SMC, news and lessons.
"""
import os

_ON = {"on", "1", "true", "yes"}


def _on(name):
    return os.getenv(name, "off").strip().lower() in _ON


def signup():
    return _on("PUBLIC_SIGNUP")


def login():
    return _on("PUBLIC_LOGIN")


def billing():
    return _on("BILLING")


def users_open():
    """Non-admin accounts can use a paid plan: both log-in and billing must be on."""
    return login() and billing()


def state():
    """For GET /plans: what the page should offer."""
    return {"signup": signup(), "public_login": login(), "billing": billing(), "demo": not users_open()}


CLOSED_SIGNUP = "Бүртгэл түр хаалттай байна."
CLOSED_LOGIN = "Нийтийн нэвтрэлт түр хаалттай байна. Зөвхөн админ нэвтэрнэ."
CLOSED_BILLING = "Багц, төлбөр түр зогссон байна."
ADMIN_ONLY = "Энэ хэсэг түр зөвхөн админд нээлттэй."
