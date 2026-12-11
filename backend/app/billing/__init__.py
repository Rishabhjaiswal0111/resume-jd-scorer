"""Plans, subscriptions, limits and platform switches (docs/adr/0018).

- catalog: the v1 plan definitions (seed only; the database is the source of truth).
- service: who is on which plan, what it allows, and the usage ledger (hold / settle).
- controls: platform-wide pause switches.
"""
