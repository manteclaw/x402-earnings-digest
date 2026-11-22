#!/usr/bin/env python3
"""Daily x402 earnings digest for an x402 service on Base.

Data source (keyless, read-only): Base Blockscout API via curl
(urllib gets HTTP 403 from this VM's egress; curl works).
  GET https://base.blockscout.com/api/v2/addresses/<WALLET>/token-transfers?type=ERC-20&token=<USDC>

What counts as an x402 settlement: an incoming USDC transfer to the service
payee wallet whose amount exactly equals one of the service's endpoint price
points (default $0.001 / $0.005 / $0.01 / $0.02, configurable). The method
was validated against one production wallet's full USDC history: across
~1,900 transfers spanning three years, price-matched incoming transfers
occurred ONLY on days the service actually received payments — zero
coincidental matches on any other day. Self-transfers (from == wallet,
e.g. the operator's own test calls) are excluded.

Attribution limit: the chain records amount, buyer and time — NOT which
endpoint was called (many endpoints typically share one price point). No
per-endpoint split is possible from chain data alone, and most x402
facilitators expose no keyless settlement query. The digest therefore
reports totals, a per-price breakdown, and buyer counts only.

State: an append-only ledger of matched settlements lives next to this
script (x402-earnings-ledger.jsonl). Normal runs fetch only recent pages
and dedupe against the ledger. `--seed` rebuilds the ledger from the full
USDC history (slow; only needed once).

Each run prints the digest (stdout) and appends a dated line to a log
file (env X402_DIGEST_LOG, default ./x402-earnings-log.md next to the
script).

Configuration (environment variables):
  X402_WALLET      (required) the service payee wallet to watch
  X402_PRICES_USD  comma-separated endpoint prices, default
                   "0.001,0.005,0.01,0.02"
  X402_DIGEST_LOG  log file path
  X402_TIMEZONE    IANA timezone for log dates, default America/New_York
"""

import json
import os
import subprocess
import sys
import time
import urllib.parse
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

WALLET = os.environ.get("X402_WALLET", "")
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"  # USDC on Base
PRICE_ATOMIC = {}
for _p in os.environ.get("X402_PRICES_USD", "0.001,0.005,0.01,0.02").split(","):
    _p = _p.strip()
    if _p:
        PRICE_ATOMIC[int(round(float(_p) * 1_000_000))] = _p
BASE = (
    "https://base.blockscout.com/api/v2/addresses/"
    f"{WALLET}/token-transfers?type=ERC-20&token={USDC}"
)
HERE = Path(__file__).resolve().parent
LEDGER = HERE / "x402-earnings-ledger.jsonl"
LOG = Path(os.environ.get("X402_DIGEST_LOG", str(HERE / "x402-earnings-log.md")))
NY = ZoneInfo(os.environ.get("X402_TIMEZONE", "America/New_York"))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def fetch(url, tries=4):
    last = None
    for i in range(tries):
        out = subprocess.run(
            ["curl", "-s", "-m", "30", "-A", UA, url],
            capture_output=True, text=True,
        )
        try:
            return json.loads(out.stdout)
        except Exception as e:  # non-JSON (rate limit page, empty body)
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Blockscout fetch failed for {url}: {last}")


def is_settlement(it):
    """Incoming USDC, not from the wallet itself, amount == a price point."""
    if it["to"]["hash"].lower() != WALLET.lower():
        return False
    if it["from"]["hash"].lower() == WALLET.lower():
        return False
    return int(it["total"]["value"]) in PRICE_ATOMIC


def record(it):
    return {
        "ts": it["timestamp"],
        "from": it["from"]["hash"],
        "value": int(it["total"]["value"]),
        "tx": it["transaction_hash"],
        "log_index": it.get("log_index"),
    }


def key(r):
    return (r["tx"], r["log_index"])


def load_ledger():
    if not LEDGER.exists():
        return []
    return [json.loads(l) for l in LEDGER.read_text().splitlines() if l.strip()]


def save_new(records):
    with LEDGER.open("a") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")


def page_transfers(max_pages):
    """Yield transfer pages, newest first."""
    url = BASE
    for _ in range(max_pages):
        d = fetch(url)
        items = d.get("items", [])
        yield items
        npp = d.get("next_page_params")
        if not npp:
            return
        url = BASE + "&" + urllib.parse.urlencode(npp)
        time.sleep(0.5)


def seed():
    seen = set()
    recs = []
    for items in page_transfers(60):
        for it in items:
            if is_settlement(it):
                r = record(it)
                if key(r) not in seen:
                    seen.add(key(r))
                    recs.append(r)
    recs.sort(key=lambda r: r["ts"])
    with LEDGER.open("w") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
    return recs


def refresh(ledger):
    """Fetch recent pages; add any settlements not already in the ledger."""
    seen = {key(r) for r in ledger}
    new = []
    for items in page_transfers(12):
        page_all_seen = True
        for it in items:
            if is_settlement(it):
                r = record(it)
                if key(r) not in seen:
                    seen.add(key(r))
                    new.append(r)
                    page_all_seen = False
        if items and page_all_seen:
            break  # reached transfers we already know about
    if new:
        save_new(sorted(new, key=lambda r: r["ts"]))
    return new


def fmt_usd(atomic):
    return f"${atomic / 1e6:,.3f}"


def digest(ledger, now):
    window_start = now - timedelta(hours=24)
    ws = window_start.strftime("%Y-%m-%dT%H:%M:%S")
    in24 = [r for r in ledger if r["ts"] >= ws]
    first_seen = {}
    for r in sorted(ledger, key=lambda r: r["ts"]):
        first_seen.setdefault(r["from"].lower(), r["ts"])
    buyers24 = {r["from"].lower() for r in in24}
    new_buyers = {b for b in buyers24 if first_seen[b] >= ws}
    all_buyers = {r["from"].lower() for r in ledger}

    total24 = sum(r["value"] for r in in24)
    total_all = sum(r["value"] for r in ledger)
    lines = []
    lines.append(
        f"x402 earnings, last 24h: {fmt_usd(total24)} — "
        f"{len(in24)} settlement{'s' if len(in24) != 1 else ''} from "
        f"{len(buyers24)} buyer{'s' if len(buyers24) != 1 else ''} "
        f"({len(new_buyers)} new, {len(buyers24) - len(new_buyers)} repeat)."
    )
    lines.append(
        f"All-time: {fmt_usd(total_all)} · {len(ledger)} settlements · "
        f"{len(all_buyers)} buyer{'s' if len(all_buyers) != 1 else ''}."
    )
    if in24:
        bd = Counter(r["value"] for r in in24)
        parts = [
            f"{n}× ${PRICE_ATOMIC[v]}" for v, n in sorted(bd.items(), reverse=True)
        ]
        lines.append("24h by price: " + ", ".join(parts) + ".")
    lines.append(
        "Counts USDC paid to the service wallet at exact endpoint prices; "
        "chain data shows amount and buyer, not which endpoint was called."
    )
    log_line = (
        f"- {now.astimezone(NY).strftime('%Y-%m-%d')} — 24h: {fmt_usd(total24)} "
        f"({len(in24)} settlements, {len(buyers24)} "
        f"buyer{'s' if len(buyers24) != 1 else ''}: {len(new_buyers)} new, "
        f"{len(buyers24) - len(new_buyers)} repeat) · all-time: {fmt_usd(total_all)} "
        f"({len(ledger)} settlements, {len(all_buyers)} "
        f"buyer{'s' if len(all_buyers) != 1 else ''})"
    )
    return "\n".join(lines), log_line


def main():
    if not WALLET:
        print(
            "error: X402_WALLET is not set — set it to the service payee "
            "wallet address to watch.",
            file=sys.stderr,
        )
        return 1
    now = datetime.now(timezone.utc)
    if "--seed" in sys.argv:
        ledger = seed()
        print(f"seeded ledger: {len(ledger)} settlements", file=sys.stderr)
    else:
        ledger = load_ledger()
        if not ledger:
            ledger = seed()
        else:
            refresh(ledger)
            ledger = load_ledger()
    text, log_line = digest(ledger, now)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    if not LOG.exists():
        LOG.write_text(
            "# x402 earnings log\n\n"
            "Daily digest lines from x402-earnings-digest.py. A settlement = an "
            "incoming USDC transfer to the service payee wallet "
            f"({WALLET}) matching an endpoint price ("
            + "/".join(f"${PRICE_ATOMIC[v]}" for v in sorted(PRICE_ATOMIC))
            + "), self-transfers excluded. Source: Base "
            "Blockscout API (keyless). Per-endpoint attribution is not possible "
            "from chain data — amount and buyer only.\n\n"
        )
    with LOG.open("a") as f:
        f.write(log_line + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
