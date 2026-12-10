"""
Elite Trading Council: five independent, deterministic analysis agents and a Council that
compares them. ADMIN-ONLY SHADOW MODE. Nothing here publishes a signal, sends a push
notification, places an order or changes the existing signal engine.

  frozen Snapshot (council.snapshot)  ->  five pure agent functions (council.agents.*)
      -> Council rules (council.council)  ->  separate MongoDB collections (council.store)

The agents are algorithmic models of *publicly documented* methods ("inspired by"). They are not
affiliated with or endorsed by the people named, and their output is not investment advice.
Rule IDs (C-S1, C-J2, B3, R4, ...) refer to research/rule_evidence_matrix.md.
See council/README.md.
"""
