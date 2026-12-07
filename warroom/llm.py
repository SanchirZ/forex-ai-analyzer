"""
The language model behind the War Room's seven roles: one call per meeting writes every agent's
commentary and the Chief's summary from the deterministic reports.

Provider: Google Gemini on its free tier (GEMINI_API_KEY from aistudio.google.com, no billing),
so the War Room costs nothing. Without a key the War Room still runs: the reports, checks and
decisions are all Python; only the written commentary is missing.

Guards:
- The model may not add numbers: every number in its text must appear in the reports it was given,
  otherwise that text is dropped and the error is logged ("unverified number").
- The model can only make the decision more careful (BUY/SELL -> WAIT), never the reverse.
- Daily call limit (WARROOM_AI_MAX_CALLS, default 30); retries with backoff on 429/5xx.
"""
import json
import os
import re
import time

import requests

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS = [os.getenv("GEMINI_MODEL", "gemini-flash-latest"), "gemini-2.5-flash", "gemini-2.0-flash"]
NUM = re.compile(r"(?<![\w.])[-+]?\d[\d,]*\.?\d*")


def configured():
    return bool(os.getenv("GEMINI_API_KEY"))


def max_calls():
    try:
        return int(os.getenv("WARROOM_AI_MAX_CALLS", "30"))
    except ValueError:
        return 30


def numbers_in(obj, acc=None):
    acc = set() if acc is None else acc
    if isinstance(obj, dict):
        for v in obj.values():
            numbers_in(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            numbers_in(v, acc)
    elif isinstance(obj, bool) or obj is None:
        pass
    elif isinstance(obj, (int, float)):
        acc.add(float(obj))
    elif isinstance(obj, str):
        for m in NUM.findall(obj):
            try:
                acc.add(float(m.replace(",", "")))
            except ValueError:
                pass
    return acc


def unverified(text, allowed):
    """Numbers in `text` that are not in the reports (small counts like 2, 15, 30 pass)."""
    bad = []
    for m in NUM.findall(text or ""):
        try:
            v = float(m.replace(",", ""))
        except ValueError:
            continue
        if abs(v) <= 60 and float(v).is_integer():
            continue                                     # counts, minutes, timeframes
        if any(abs(v - a) <= max(0.011, abs(a) * 0.0002) for a in allowed):
            continue
        bad.append(m)
    return bad


ROLES = {
    "chart": "Chart Analyst — олон timeframe-ийн чиг хандлага, бүтэц, дэмжлэг/эсэргүүцэл",
    "liquidity": "Liquidity Analyst — liquidity sweep, BOS, CHoCH, order block, FVG",
    "strategy": "Strategy Researcher — стратегийн санал ба түүний түүх",
    "backtest": "Backtest Specialist — бодит статистик",
    "risk": "Risk Manager — entry, SL, TP, R:R, эрсдэл",
    "auditor": "Signal Auditor — бие даасан шалгалт, сул сигналыг татгалзана",
}

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "agents": {"type": "OBJECT", "properties": {k: {"type": "OBJECT", "properties": {
            "comment": {"type": "STRING"}, "challenge": {"type": "STRING"}}, "required": ["comment"]} for k in ROLES}},
        "chief": {"type": "OBJECT", "properties": {
            "summary": {"type": "STRING"}, "wait_instead": {"type": "BOOLEAN"}, "wait_reason": {"type": "STRING"},
            "answer": {"type": "STRING"}}, "required": ["summary", "wait_instead"]},
    },
    "required": ["agents", "chief"],
}

INSTRUCTIONS = """Чи бол XAUUSD арилжааны "AI War Room"-ын 7 гишүүний дүрд тоглох нэг модель.
Гишүүн бүрийн тайланг (JSON) Python бодож гаргасан, тоонууд нь шалгагдсан бодит өгөгдөл.

ДҮРЭМ:
1. Зөвхөн өгөгдсөн тайлан доторх тоог ашигла. Шинэ үнэ, тоо, статистик, мэдээ ЗОХИОЖ БОЛОХГҮЙ.
   Тоо хэрэгтэй бол тайланд яг байгаагаар нь бич. Өгөгдөл "DATA UNAVAILABLE" бол тэгж хэл.
2. Гишүүн бүр (agents.<id>.comment) өөрийн тайлангийн гол дүгнэлтийг 1-2 өгүүлбэрээр монголоор тайлбарла.
3. Өөр гишүүний дүгнэлттэй тайлангийн өгөгдөл зөрж байвал agents.<id>.challenge-д тэр зөрүүг бич (үгүй бол хоосон).
4. chief.summary: бүх тайлан, маргааныг нэгтгэсэн 2-4 өгүүлбэр. Python-ы шийдвэрийг (decision) тайлбарла.
5. chief.wait_instead: Python BUY/SELL гэсэн ч тайлан доторх эрсдэл илт өндөр бол true (WAIT болгоно). Зөвхөн
   илүү болгоомжтой болгож болно; WAIT-ийг BUY/SELL болгож болохгүй.
6. Админы асуулт (task) байвал chief.answer-т тайланд үндэслэн хариул. Ашиг амлахгүй."""


def _post(model, key, body):
    return requests.post(URL.format(model=model), params={"key": key}, json=body, timeout=60)


def discuss(task, reports, decision, usage):
    """One call: commentary for every role and the Chief. Returns (result, info). result is None
    when there is no key, the daily limit is reached, or the call failed (info says why)."""
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        return None, {"status": "off", "error": "GEMINI_API_KEY тохируулаагүй: AI тайлбаргүй (тооцоо, шийдвэр хэвийн)."}
    if usage.get("calls", 0) >= max_calls():
        return None, {"status": "limit", "error": f"Өдрийн AI дуудлагын хязгаар ({max_calls()}) хүрсэн."}
    payload = {"task": task, "decision": decision, "reports": reports, "roles": ROLES}
    body = {"systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
            "contents": [{"role": "user", "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 2048, "responseMimeType": "application/json",
                                 "responseSchema": SCHEMA}}
    t0 = time.time()
    last = None
    for model in dict.fromkeys(MODELS):
        for attempt in range(3):
            try:
                r = _post(model, key, body)
            except requests.RequestException as exc:
                last = f"{type(exc).__name__}"
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 404:
                last = f"{model}: 404"
                break                                   # try the next model name
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"{model}: HTTP {r.status_code}"
                time.sleep(4 * (attempt + 1))
                continue
            if r.status_code >= 400:
                return None, {"status": "error", "error": f"{model}: HTTP {r.status_code} {r.text[:160]}", "ms": int((time.time() - t0) * 1000)}
            usage["calls"] = usage.get("calls", 0) + 1
            data = r.json()
            meta = data.get("usageMetadata") or {}
            usage["in_tokens"] = usage.get("in_tokens", 0) + int(meta.get("promptTokenCount") or 0)
            usage["out_tokens"] = usage.get("out_tokens", 0) + int(meta.get("candidatesTokenCount") or 0)
            try:
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                res = json.loads(text)
            except (KeyError, IndexError, ValueError) as exc:
                return None, {"status": "error", "error": f"AI хариу уншигдсангүй: {type(exc).__name__}", "model": model,
                              "ms": int((time.time() - t0) * 1000)}
            allowed = numbers_in(payload)
            dropped = []
            for k, a in (res.get("agents") or {}).items():
                for f in ("comment", "challenge"):
                    bad = unverified(a.get(f), allowed)
                    if bad:
                        dropped.append(f"{k}.{f}: {', '.join(bad[:3])}")
                        a[f] = ""
            c = res.get("chief") or {}
            for f in ("summary", "wait_reason", "answer"):
                bad = unverified(c.get(f), allowed)
                if bad:
                    dropped.append(f"chief.{f}: {', '.join(bad[:3])}")
                    c[f] = ""
            return res, {"status": "ok", "model": model, "ms": int((time.time() - t0) * 1000),
                         "tokens": int(meta.get("totalTokenCount") or 0), "dropped": dropped}
    return None, {"status": "error", "error": last or "unknown", "ms": int((time.time() - t0) * 1000)}
