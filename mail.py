"""
E-mail for password reset codes, over SMTP (a Gmail address with an app password works).

Environment (Render):
  SMTP_USER   the sending address, e.g. yourname@gmail.com
  SMTP_PASS   its app password (Google account -> Security -> App passwords)
  SMTP_HOST   optional, default smtp.gmail.com
  SMTP_PORT   optional, default 465 (SSL)
  SMTP_FROM   optional display name, default "Forex AI Analyzer"
"""
import os
import smtplib
import ssl
from email.message import EmailMessage


def configured():
    return bool(os.getenv("SMTP_USER") and os.getenv("SMTP_PASS"))


def send(to, subject, text):
    user, pw = os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASS", "").replace(" ", "")
    host, port = os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", "465"))
    msg = EmailMessage()
    msg["From"] = f'{os.getenv("SMTP_FROM", "Forex AI Analyzer")} <{user}>'
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(text)
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=20) as s:
            s.login(user, pw)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(user, pw)
            s.send_message(msg)
