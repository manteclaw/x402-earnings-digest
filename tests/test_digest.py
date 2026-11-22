#!/usr/bin/env python3
"""Unit tests for x402-earnings-digest.py (pure functions, no network).

Run: python3 tests/test_digest.py   (exits 0 on PASS)
"""
import importlib.util
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "digest", os.path.join(HERE, "..", "x402-earnings-digest.py")
)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)

WALLET = "0x1111111111111111111111111111111111111111"
BUYER_A = "0x2222222222222222222222222222222222222222"
BUYER_B = "0x3333333333333333333333333333333333333333"
d.WALLET = WALLET


def item(frm, to, value, ts="2026-11-21T04:44:00.000000Z", tx="0xabc", idx=0):
    return {
        "from": {"hash": frm},
        "to": {"hash": to},
        "total": {"value": str(value)},
        "timestamp": ts,
        "transaction_hash": tx,
        "log_index": idx,
    }


def rec(frm, value, ts, tx, idx=0):
    return {"ts": ts, "from": frm, "value": value, "tx": tx, "log_index": idx}


def main():
    # is_settlement
    assert d.is_settlement(item(BUYER_A, WALLET, 10000)) is True
    assert d.is_settlement(item(BUYER_A, WALLET, 20000)) is True
    assert d.is_settlement(item(WALLET, WALLET, 10000)) is False, "self-transfer"
    assert d.is_settlement(item(BUYER_A, WALLET, 12345)) is False, "off-price"
    assert d.is_settlement(item(WALLET, BUYER_A, 10000)) is False, "outgoing"
    print("is_settlement: PASS")

    # digest math: fixed 'now', settlements inside/outside the 24h window
    now = datetime(2026, 11, 22, 12, 0, 0, tzinfo=timezone.utc)
    recent = (now - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    old = (now - timedelta(days=10)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
    ledger = [
        rec(BUYER_A, 10000, recent, "0x1"),
        rec(BUYER_A, 20000, recent, "0x2"),
        rec(BUYER_B, 10000, old, "0x3"),
    ]
    text, log_line = d.digest(ledger, now)
    assert "last 24h: $0.030" in text, text
    assert "2 settlements from 1 buyer (1 new, 0 repeat)" in text, text
    assert "All-time: $0.040" in text and "3 settlements" in text, text
    assert "24h by price: 1× $0.02, 1× $0.01" in text, text
    print("digest: PASS")

    # empty ledger -> clean zero day
    text, _ = d.digest([], now)
    assert "last 24h: $0.000" in text and "All-time: $0.000" in text, text
    print("digest empty: PASS")

    # no wallet configured -> main() refuses with exit 1
    d.WALLET = ""
    assert d.main() == 1
    print("wallet guard: PASS")

    print("ALL TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
