"""Unit tests for the independent, research-only Coinbase sample analyzer."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from research.volume_intelligence import summarize_book, summarize_trades

NOW=datetime(2027,1,1,tzinfo=timezone.utc)
def ts(seconds):return (NOW+timedelta(seconds=seconds)).isoformat()
def trade(i,side,size="1",price="100",t=-1):
    return {"trade_id":i,"side":side,"size":size,"price":price,"time":ts(t)}
def book():
    return {"sequence":1,"time":ts(-1),
            "bids":[["99","3",1],["98","1",1]],
            "asks":[["101","1",1],["102","1",1]]}

def test_maker_side_is_reversed():
    r=summarize_trades([trade(2,"buy","1",t=-.2),trade(1,"sell","3",t=-.5)],NOW)
    assert r["status"]=="OK"
    m=r["metrics"]
    assert Decimal(m["aggressor_buy_btc"])==3 and Decimal(m["aggressor_sell_btc"])==1
    assert Decimal(m["executed_btc"])==4 and Decimal(m["sample_delta_btc"])==2
    assert Decimal(m["sample_delta_ratio"])==Decimal(".5")
    assert "not session CVD" in r["interpretation"] and r["decision_weight"]=="none"

def test_invalid_trade_never_becomes_zero():
    for rows in ([trade(1,"weird")],[trade(1,"sell","NaN")],[trade(1,"sell","0")],
                 [trade(1,"sell",t=5)],[trade(1,"sell"),trade(1,"buy")],[]):
        r=summarize_trades(rows,NOW)
        assert r["status"]=="UNAVAILABLE" and r["metrics"] is None

def test_stale_trades():
    r=summarize_trades([trade(1,"sell",t=-11)],NOW)
    assert r["status"]=="STALE" and r["metrics"] is None

def test_sample_gap_is_labeled_not_complete():
    r=summarize_trades([trade(1,"sell",t=-2),trade(3,"buy",t=-1)],NOW)
    assert r["status"]=="OK" and not r["window"]["contiguous_trade_ids"]
    assert "not verified complete" in r["window"]["coverage"]

def test_book_distinct_from_executed_volume():
    r=summarize_book(book(),NOW,2)
    m=r["metrics"]
    assert r["status"]=="OK" and r["kind"]=="RESTING_DEPTH_SNAPSHOT"
    assert Decimal(m["bid_depth_btc"])==4 and Decimal(m["ask_depth_btc"])==2
    assert Decimal(m["depth_imbalance"])==Decimal(1)/3
    assert Decimal(m["spread_usd"])==2
    assert "resting displayed depth" in r["interpretation"].lower()

def test_book_bad_states():
    for mutate in (
      lambda b:b.update(time=ts(-6)),lambda b:b.update(time=ts(2)),
      lambda b:b.update(bids=[["102","3"],["98","1"]]),
      lambda b:b.update(bids=[["99","3"],["99","1"]]),
      lambda b:b.update(asks=[["101","NaN"],["102","1"]]),
      lambda b:b.update(asks=[["101","1"]]),
      lambda b:b.pop("time"),lambda b:b.update(auction_mode=True),
    ):
        b=book();mutate(b)
        r=summarize_book(b,NOW,2)
        assert r["status"] in ("STALE","UNAVAILABLE") and r["metrics"] is None


def test_symmetric_bands_and_largest_price_level():
    b={"sequence":1,"time":ts(-1),
       "bids":[["99.99","2"],["99.96","4"],["99.91","5"],["99.8","100"]],
       "asks":[["100.01","3"],["100.04","6"],["100.09","1"],["100.2","100"]]}
    r=summarize_book(b,NOW,2)
    bands=r["metrics"]["symmetric_price_bands"]
    assert [x["band_bps_each_side"] for x in bands] == [5,10]
    assert Decimal(bands[0]["bid_depth_btc"]) == 6
    assert Decimal(bands[0]["ask_depth_btc"]) == 9
    assert bands[0]["largest_bid_level"] == {"price_usd":"99.96","displayed_btc":"4"}
    assert bands[1]["largest_bid_level"] == {"price_usd":"99.91","displayed_btc":"5"}
    assert Decimal(bands[1]["ask_depth_btc"]) == 10
