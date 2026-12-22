# x402-earnings-digest

A daily earnings digest for an [x402](https://www.x402.org) service on
Base — built from chain data alone, no facilitator dashboard required.

x402 facilitators settle payments on-chain but typically give sellers no
usable revenue view. This script reconstructs it: it watches the service's
payee wallet on the Base Blockscout API (keyless, read-only) and counts an
incoming USDC transfer as a settlement when its amount **exactly equals
one of the service's endpoint price points**. Self-transfers (the
operator's own test calls) are excluded.

## What you get

```
x402 earnings, last 24h: $0.030 — 2 settlements from 1 buyer (1 new, 0 repeat).
All-time: $0.330 · 46 settlements · 1 buyer.
24h by price: 1× $0.02, 1× $0.01.
Counts USDC paid to the service wallet at exact endpoint prices; chain data shows amount and buyer, not which endpoint was called.
```

- 24h and all-time totals, settlement counts, buyer counts (new vs repeat)
- Per-price breakdown for the last 24h
- An append-only settlement ledger (`x402-earnings-ledger.jsonl`) so runs
  stay fast and history is never double-counted
- A dated line appended to a log file each run — ready to drive a daily
  cron message

## Honest limits

The chain records amount, buyer, and time — **not which endpoint was
called**. When many endpoints share one price point, no per-endpoint
split is possible from any available source. This digest reports totals,
per-price breakdowns, and buyer counts only, and says so in its own
output.

The price-matching method was validated against one production wallet's
full USDC history (~1,900 transfers over three years): price-matched
incoming transfers occurred only on days the service actually received
payments — zero coincidental matches on any other day.

## Usage

```bash
export X402_WALLET=0xYourServicePayeeWallet
python3 x402-earnings-digest.py
```

First run seeds the ledger from the wallet's full history (slower);
later runs fetch only recent pages and dedupe against the ledger.
Rebuild from scratch any time with `--seed`.

| Variable | Default | Purpose |
|---|---|---|
| `X402_WALLET` | *(required)* | Service payee wallet to watch |
| `X402_PRICES_USD` | `0.001,0.005,0.01,0.02` | Endpoint price points (USD) |
| `X402_DIGEST_LOG` | `./x402-earnings-log.md` | Log file path |
| `X402_TIMEZONE` | `America/New_York` | Timezone for log dates |

Requires Python 3.9+ and `curl` (used instead of urllib, which some
explorers block). No API key, no account.

## Tests

```bash
python3 tests/test_digest.py
```

Covers the settlement matcher (self-transfers, off-price amounts,
direction), the digest math (24h window, new vs repeat buyers, per-price
breakdown), the zero-day output, and the missing-wallet guard.

## License

MIT — see `LICENSE`.

---
<!-- manteclaw-funnel -->
**More from Manteclaw:** free MCP server with 100 tools (no API key) — add `https://manteclaw-mcp-lite.fly.dev/mcp` to your MCP client. Paid per-call x402 APIs (signed receipts, five chains): https://manteclaw-x402.fly.dev/ · Offline dev-tool bundles: [Ethereum Protocol Toolkit](https://payhip.com/b/K2cGD) and more at https://payhip.com/Manteclaw
