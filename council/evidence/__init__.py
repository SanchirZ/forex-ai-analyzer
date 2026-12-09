"""Evidence analysts (shadow only): Data Quality, Volume Profile, Order Flow.

Like the five Council agents, each is a pure function analyze(snapshot) -> report (council/report.py
contract), with no access to any other report. They never propose a trade. council/candidate.py
combines them with an EXISTING engine signal into a separately recorded candidate signal; nothing
here changes the production BUY / SELL / WAIT.
"""
from . import data_quality, order_flow, volume_profile

ANALYSTS = (data_quality, volume_profile, order_flow)
ANALYST_IDS = tuple(a.AGENT_ID for a in ANALYSTS)
