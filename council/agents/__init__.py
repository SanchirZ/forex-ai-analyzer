"""The five agents. Each module exposes AGENT_ID and analyze(snapshot) -> report dict.

An agent is a pure function of the frozen snapshot: no I/O, no clock (it uses snapshot.taken_at),
no randomness, and no access to any other agent's report (the runner calls each one with the
snapshot only, see council.runner.run_agents).
"""
from . import brooks, druckenmiller, ptj, raschke, soros

AGENTS = (soros, ptj, druckenmiller, brooks, raschke)
AGENT_IDS = tuple(a.AGENT_ID for a in AGENTS)
