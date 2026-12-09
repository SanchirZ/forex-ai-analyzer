"""Missed-opportunity detector (opportunity.py): moves are found after the fact, each is judged
against the decision log, and a late or missed move gets one reason."""
import opportunity

T0 = 1_800_000_000 // 300 * 300


def candles(closes, t0=T0, sec=300):
    return [{"t": t0 + k * sec, "o": c, "h": c + 0.5, "l": c - 0.5, "c": c, "v": 1.0} for k, c in enumerate(closes)]


def hourly(n=60, atr=4.0):
    return [{"t": T0 - (n - k) * 3600, "o": 2000, "h": 2000 + atr / 2, "l": 2000 - atr / 2, "c": 2000, "v": 1}
            for k in range(n)]


def entry(t, overall, price, tf=None, status="ok"):
    return {"t": t, "overall": overall, "price": price, "data_status": status, "tf": tf or {}}


def test_a_ten_dollar_rise_and_fall_are_two_moves():
    closes = [2000] * 5 + [2000 + 2 * k for k in range(1, 7)] + [2012 - 2 * k for k in range(1, 7)] + [2000] * 3
    mv = opportunity.moves(candles(closes), hourly())
    assert [m["dir"] for m in mv] == [1]                    # the fall is not finished (no 8 $ rebound yet)
    assert mv[0]["size"] == 12 and mv[0]["atr1h"] == 4.0


def test_signal_before_the_move_counts_early():
    mv = {"t0": T0, "t1": T0 + 3600, "p0": 2000, "p1": 2012, "dir": 1, "atr1h": 4.0, "size": 12}
    log = [entry(T0 - 60, "BUY", 1999.5), entry(T0 + 600, "BUY", 2004)]
    assert opportunity.classify(mv, log)[0] == "early"


def test_signal_after_half_the_move_is_late():
    mv = {"t0": T0, "t1": T0 + 3600, "p0": 2000, "p1": 2012, "dir": 1, "atr1h": 4.0, "size": 12}
    log = [entry(T0 + 60 * k, "WAIT", 2000 + k * 0.2) for k in range(40)] + [entry(T0 + 2460, "BUY", 2009)]
    status, why, _ = opportunity.classify(mv, log)
    assert (status, why) == ("late", "d_too_late")


def test_missed_with_stale_data_is_a_data_problem():
    mv = {"t0": T0, "t1": T0 + 3600, "p0": 2000, "p1": 2012, "dir": 1, "atr1h": 4.0, "size": 12}
    log = [entry(T0 + 60 * k, "DATA UNAVAILABLE", 2000, status="unavailable") for k in range(60)]
    assert opportunity.classify(mv, log)[:2] == ("missed", "a_data")


def test_missed_with_an_opposite_timeframe_is_a_trend_conflict():
    mv = {"t0": T0, "t1": T0 + 3600, "p0": 2000, "p1": 2012, "dir": 1, "atr1h": 4.0, "size": 12}
    tf = {"5m": {"signal": "BUY"}, "15m": {"signal": "WAIT"}, "1h": {"signal": "SELL", "ema_up": False}}
    log = [entry(T0 + 60 * k, "WAIT", 2000, tf=tf) for k in range(60)]
    assert opportunity.classify(mv, log)[:2] == ("missed", "b_trend_conflict")


def test_missed_with_trend_along_but_rsi_capped_is_too_strict():
    mv = {"t0": T0, "t1": T0 + 3600, "p0": 2000, "p1": 2012, "dir": 1, "atr1h": 4.0, "size": 12}
    tf = {k: {"signal": "WAIT", "ema_up": True, "why": [{"code": "rsi_overbought"}]} for k in ("5m", "15m", "1h")}
    log = [entry(T0 + 60 * k, "WAIT", 2000, tf=tf) for k in range(60)]
    status, why, snap = opportunity.classify(mv, log)
    assert (status, why) == ("missed", "c_too_strict") and snap["t"] == T0 + 900   # 25% of the move


def test_news_near_the_start_comes_first():
    mv = {"t0": T0, "t1": T0 + 3600, "p0": 2000, "p1": 2012, "dir": 1, "atr1h": 4.0, "size": 12}
    log = [entry(T0 + 60 * k, "WAIT", 2000) for k in range(60)]
    assert opportunity.classify(mv, log, news={"title": "Non-Farm Payrolls"})[1] == "e_news_or_vol"


def test_log_keeps_one_day_in_memory():
    opportunity._mem.clear()
    for k in range(3):
        opportunity.remember({"t": T0 + k * 50000})
    assert [e["t"] for e in opportunity.entries(0, 10 ** 12)] == [T0 + 50000, T0 + 100000]
    opportunity._mem.clear()
