"""index.html: the admin key is not kept in the browser any more, and the audit log view escapes
everything it shows."""
import os
import re

HTML = open(os.path.join(os.path.dirname(__file__), "..", "index.html"), encoding="utf-8").read()


def test_admin_key_not_saved():
    assert 'sessionStorage.setItem("fxa_admin"' not in HTML
    assert 'localStorage.setItem("fxa_admin"' not in HTML
    assert 'sessionStorage.getItem("fxa_admin")' not in HTML
    assert 'sessionStorage.removeItem("fxa_admin")' in HTML           # an old saved key is cleared


def test_audit_view_present_and_escaped():
    assert 'data-act="audit"' in HTML and 'act.dataset.act==="audit")adminAudit()' in HTML
    fn = HTML[HTML.index("async function adminAudit"):HTML.index("const planTxt")]
    cells = re.findall(r"<td>\$\{(.*?)\}</td>", fn)
    assert cells and all(c.startswith("esc(") for c in cells), cells
    assert "innerHTML" in fn and "/admin/audit" in fn


def test_verification_ui():
    assert 'data-act="verify-send"' in HTML and 'data-act="verify-confirm"' in HTML
    assert '"/auth/verify/send"' in HTML and '"/auth/verify/confirm"' in HTML
    assert "баталгаажаагүй" in HTML and "verifyLine(ACCESS.user)" in HTML


def test_stale_price_and_unavailable_data_are_shown():
    assert "function priceTime(d)" in HTML and "хуучирсан" in HTML
    assert 'setStatus("error","Өгөгдөл хуучирсан")' in HTML
    assert ".UNAVAILABLE{color:" in HTML                # per-timeframe UNAVAILABLE is styled, not hidden


def test_owner_only_buttons_hidden_from_admins():
    view = HTML[HTML.index("admin:()=>`"):HTML.index("async function redeem")]
    gated = view[view.index("${isOwner()?"):]
    for act in ("pushinfo", "mkadmin", "rmadmin", "deluser", "audit", "revoke"):
        assert f'data-act="{act}"' in gated and f'data-act="{act}"' not in view[:view.index("${isOwner()?")]
    assert 'ACCESS.user.role==="owner"' in HTML and '"/admin/sessions/revoke"' in HTML
