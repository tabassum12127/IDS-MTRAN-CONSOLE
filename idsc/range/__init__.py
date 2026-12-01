"""The Red Team Range engine (role C): a closed catalogue of scenarios that create labelled
connection summaries for a fictional Sandbox Office. Pure functions, no I/O.

Safety boundary (docs/adr/0008): the Range never builds packets, payloads or addresses and
never imports networking or process modules. tests/range/test_safety.py enforces this.
"""
