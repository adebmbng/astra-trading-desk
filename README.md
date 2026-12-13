# Astra Trading Desk

A self-hosted market monitor and paper journal for investors who measure returns in Indonesian rupiah. Compare completed sessions across IDX, US stocks, gold, crypto and USD/IDR. Inspect candles and volume, size a paper position, or write down why you passed. No brokerage connection or order execution.

## Build and test

Use a trusted single-user POSIX host with Python 3.9 (tested), system timezone data, curl and Node 24 with npm. From a fresh checkout:

```sh
mkdir -p cache/scratch
export TMPDIR="$PWD/cache/scratch"
cd workspace/live
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
npm run build
.venv/bin/python -m unittest discover
(cd ../scanner && python3 -m unittest discover)
(cd ../intel && python3 -m unittest discover)
(cd ../desk && python3 checks.py)
```

`workspace/live` serves a FastAPI API and local React bundle, with watchlists, journal and paper positions in SQLite. `workspace/desk` builds dated, standalone HTML. [Intelligence](workspace/intel/README.md) and the [scanner](workspace/scanner/README.md) produce independent snapshots. To populate them, run `python3 run.py` inside each module. In `workspace/desk`, run `python3 refresh.py` once to create the baseline and `python3 morning.py` for later reports. These commands request public data; they do not send messages. Optional browser checks need Playwright and Chrome; snapshot integration tests require generated local input.

## Discovery and research

Run `python3 scripts/live_directory.py` from the checkout root with `HERMES_HOME` unset or pointing at this dedicated checkout. Schedule daily after 07:00 WIB (UTC midnight). A validated directory is reused for the UTC day; failed batches preserve the previous snapshot. After 36 hours quantitative screens are withheld. Use **Markets → Explore all markets & lists** or select a scanner candidate. Search returns up to 80 matches at once; refine with a ticker, company or filters. Positive trailing P/E has a ceiling, turnover (close × volume in quote units), trailing revenue growth YoY and daily RSI have floors. Missing values never pass a numeric filter. Screen data is a delayed TradingView snapshot, not an executable quote. See `directory35.py` for units and symbol translation limitations.

Detail fetches Yahoo history on demand. Prices and availability may differ from directory data; not every translated ticker has a feed. Broader instruments do not assume a currency conversion for historical returns. Save private research, comma-separated named lists and an optional price crossing target. Research targets use the price alert switch, quiet hours and shared daily budget. Up to 40 active research targets are supported. The background worker checks targets and open paper marks in bounded batches. Alerts need successive eligible observations, not just a price beyond a threshold. No backfill. Paper longs support IDR stocks (100-share lots), USD equities, ETFs and USD crypto, not derivatives or FX. Check the mark and FX before interpreting estimates.

## Private deployment

Build first. Copy [the environment template](deploy/environment.example) **outside** the repository. Set `ASTRA_HOST` to the exact lowercase HTTPS authority including any nonstandard port. Set `ASTRA_OWNER_SHA256` to the lowercase SHA-256 hex digest of the exact authenticated Tailscale login, encoded as UTF-8 without a newline. Keep both private. Load the environment in the service process and scheduled adapters. An absent owner or placeholder host denies access.

From `workspace/live`, run `.venv/bin/python service.py` in the foreground or use `.venv/bin/python supervise.py` for local restart-on-exit. Use only one supervisor. This binds `127.0.0.1:18765`. Use **tailnet-only** Tailscale Serve HTTPS, mapping the chosen authority to that listener. Never expose it through Funnel, a LAN listener or a proxy that passes through user-supplied identity headers. The server trusts the local host and Serve's replacement of identity headers; it is unsuitable for untrusted local users. Check unauthenticated loopback requests return 403, the owner gets 200 via Serve, and other users are denied. Do not share state responses or browser credentials.

## Optional automation

Scripts in `scripts/` assume the checkout layout and check the profile root if `HERMES_HOME` is set. Install in a dedicated environment, never initialize Git over an existing agent profile. Create `cache/scratch` before scheduling. No jobs are registered by cloning. Suggested script-only schedule in Asia/Jakarta:

| Adapter | Cadence | Output |
| --- | --- | --- |
| `live_intel.py` / `live_scanner.py` | Every 10 / 30 minutes | Local files only |
| `live_directory.py` | Daily 07:10 | Local directory and quantitative screens |
| `live_backup.py` | Daily 02:45 | Local SQLite backup with isolated restore check |
| `desk_brief.py` | Daily 08:15 | New closes only |
| `live_midday.py`, `live_close.py`, `live_prep.py` | Weekdays 12:15, 16:30, 19:30 | Session summaries |
| `live_sunday.py` | Sunday 18:30 | Week ahead |
| `live_alerts.py` | Every 5 minutes | Filtered events; empty stdout means silence |

Send report output only to a private destination supporting `MEDIA:` attachments. Emission updates deduplication state; it is not a delivery receipt. Use temporary directories for tests. Keep backups encrypted and off the public repository. Stop the service before restoring a verified backup to a fresh database; preserve the original and sidecars. Never replace the database during code upgrades.

## Limits and licensing

Markets can be closed, delayed, unavailable or stale. Holiday handling is approximate. Foreign returns need FX at both endpoints. GLD is an ETF, not Antam bullion. Independent fallback coverage varies. No guarantee of complete news, event verification, market data or trading performance. Research only, not financial advice. Respect provider terms, rate limits and data rights. No generated prices, user data or bundled binaries are distributed.

Original code: [MIT](LICENSE). See [NOTICE](NOTICE) for dependencies, including [TradingView Lightweight Charts™](https://www.tradingview.com/). Keep its attribution visible.
