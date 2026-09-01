# News Source Expansion Guide

This project supports supplemental news inputs beyond EODHD. The implementation borrows the practical source set from TradingAgents and normalizes every source into the same article schema consumed by [stocksnet/news.py](../stocksnet/news.py).

## Source Coverage

Built-in adapters:

- `eodhd`: EODHD `/news` and `/sentiments`.
- `yfinance`: Yahoo/yfinance news when the optional `yfinance` package is installed.
- `stocktwits`: public StockTwits symbol stream.
- `reddit`: configured subreddit search with JSON and RSS fallback.
- `telegram`: Telethon-based channel message search from configured Telegram channels.
- `gdelt`: public GDELT DOC 2.0 article search.
- `sec`: SEC company ticker mapping plus `data.sec.gov/submissions`.
- `rss`: official RSS feeds from [config/news_sources.json](../config/news_sources.json).

The default registry includes NVIDIA Newsroom, NVIDIA Blog, Apple Newsroom, Federal Reserve RSS feeds, and Reddit source definitions. Add company official feeds there instead of writing one-off collectors.

Telegram channels live in [config/telegram_channels.json](../config/telegram_channels.json). All currently listed channels are explicitly disabled and marked unverified. Keep this file to public channels or channels your account may read, and enable a channel only after ownership, redistribution rights, trust tier, entity scope, review date, and independence group are documented. Raw string entries also default to disabled.

## Collection Contract

Ticker news and discovery workflows fetch source adapters in parallel, then merge results in the requested source order so downstream scoring remains deterministic. Adapter count is not automatically independent-source count: normalized-title duplicates are collapsed and forwarded/syndicated copies must not be treated as confirmation. Each adapter keeps its own `source_status` entry; source failures are coverage limits and do not fail the whole bundle. `source_status` includes `duration_seconds` for source-level audit timing. Advisory always recomputes analysis from raw articles; a caller-supplied methodology version, stance, confidence, or aggregate score is not treated as an integrity proof.

News analysis methodology `2.2.0` applies issuer/entity, timestamp, trust, and duplicate gates to build a monitoring queue. Every deterministic news item—including SEC and issuer-RSS-labelled items—has zero directional impact until ingestion supplies an authenticated provenance envelope; a URL hostname, registry source ID, or caller boolean is not identity proof. Future-dated or missing-date items are also gated. A query-injected or vendor symbol tag alone is insufficient for entity-relevant monitoring.

Standalone bundles record `decision_time`, `retrieved_at`, `point_in_time_certified=false`, and `historical_replay_supported=false`. Publication/SEC acceptance time is retained, but it does not prove that every item was available to a historical decision process.

Service-internal fan-out stays conservative. Reddit subreddit/query loops, GDELT query loops, RSS feed loops, and Telegram channel loops are not parallelized at the project layer because those requests share the same service-level rate limits and authentication policy.

## Commands

List configured sources:

```bash
uv run python scripts/news_sources.py list-sources
```

Fetch a supplemental bundle:

```bash
uv run python scripts/news_sources.py fetch NVDA.US \
  --sources stocktwits reddit telegram gdelt sec rss \
  --days 14 \
  --limit 20 \
  --output data/nvda-news-bundle.json
```

Use all adapters:

```bash
uv run python scripts/news_sources.py fetch NVDA.US --sources all --days 14
```

Merge a supplemental bundle into advisory analysis:

```bash
uv run python scripts/advisor.py analyze NVDA.US \
  --fetch-eodhd \
  --news-json data/nvda-news-bundle.json \
  --format markdown
```

Fetch supplemental sources directly inside advisory:

```bash
uv run python scripts/advisor.py analyze NVDA.US \
  --fetch-eodhd \
  --fetch-news-sources stocktwits reddit telegram gdelt sec rss \
  --manual-news-json data/manual-notes.jsonl
```

Discover candidate stocks from all configured source flows:

```bash
uv run python scripts/news_sources.py discover \
  --sources all \
  --request "지금 당장 투자할만한 AI / 반도체 / 인프라 종목을 추천해주세요" \
  --output data/discovery.json
```

The default discovery queue is strict: three-day lookback, 20 items per source, top 30 candidates, two-day decay half-life, at least two independent sources, at least one trusted source, and equity-only instrument validation. Override these only when deliberately widening or narrowing the review queue:

```bash
uv run python scripts/news_sources.py discover \
  --sources all \
  --min-sources 1 \
  --min-trusted-sources 0 \
  --asset-scope equity_or_etf
```

Discovery scoring applies source weights, trust-tier weights, and time decay. By default it validates top candidates with yfinance quote metadata and keeps only equities. Use `--asset-scope equity_or_etf` for ETFs or `--asset-scope all` for every detected instrument.

When a natural-language request contains themes, pass it through `--request` or set `--theme` explicitly. The bundle records inferred themes in `metadata.scoring.themes`, annotates each returned candidate with `theme_fit`, and keeps rejected off-theme candidates in `rejected_candidates` with `theme_mismatch` evidence for audit.

## Telegram

Telegram collection uses Telethon. Telethon creates a local session file and uses `TelegramClient(session, api_id, api_hash)` with async message iteration. Get `TELEGRAM_API_ID` and `TELEGRAM_API_HASH` from Telegram's API development flow, then fill `.env`:

```dotenv
TELEGRAM_API_ID=
TELEGRAM_API_HASH=
TELEGRAM_SESSION=.cache/telegram.session
TELEGRAM_PHONE=
```

Authorize once:

```bash
uv run python scripts/news_sources.py telegram-auth --phone "+8210..."
```

Channel history collection requires a user session. Bot sessions cannot call Telegram history APIs for this workflow, so the project does not expose bot auth. If the status says the current session is authenticated as a bot, reset the session and authenticate by phone:

```bash
uv run python scripts/news_sources.py telegram-auth --reset-session --phone "+8210..."
```

You can also set `TELEGRAM_PHONE=+8210...` in `.env` and run `telegram-auth --reset-session`.

Telegram uses a local Telethon SQLite session. The project serializes access to the configured session with a sibling `.lock` file and forces the session plus SQLite sidecars to owner-only `0600`. If `database is locked` still appears, stop other running advisory/news commands and rerun `telegram-auth --reset-session` after they exit.

Add public channels or channels your account may read to `config/telegram_channels.json`:

```json
{
  "source_id": "telegram_example_research",
  "publisher": "Example Research Channel",
  "entity": "@example_channel",
  "enabled": true,
  "trust_tier": "broker_research",
  "verified_owner": true,
  "reviewed_at": "2026-09-02",
  "independence_group": "example_broker",
  "entity_hints": ["GLOBAL_MACRO"],
  "tags": ["telegram", "macro", "broker_research"]
}
```

For ticker-specific analysis, Telegram search defaults to the ticker root. Use a channel-level `query` when a market-wide channel needs a fixed search term. Telegram messages are never directional merely because they matched the search; they need independent primary/high-quality corroboration.

## GDELT Rate Limits

GDELT is a public API and can return `429 Too Many Requests` when several advisory or discovery runs query it at once. The project serializes GDELT calls through `.cache/gdelt.lock`, records the last request timestamp, and retries `429` responses after `Retry-After` or the local minimum interval.

Tune the minimum interval when needed:

```dotenv
STOCKSNET_GDELT_MIN_INTERVAL_SECONDS=2.5
```

Use a larger value when running many analyses in parallel. GDELT failures remain data-quality limits and must not be interpreted as evidence that no relevant news exists.

## Manual Input

Print a template:

```bash
uv run python scripts/news_sources.py manual-template NVDA.US
```

Append one manual item to JSONL:

```bash
uv run python scripts/news_sources.py manual-article NVDA.US \
  --title "WSJ note: cloud capex remains resilient" \
  --content "User-written summary of the relevant points." \
  --source manual_wsj \
  --publisher "Wall Street Journal" \
  --url "https://www.wsj.com/..." \
  --tags manual capex ai \
  --sentiment 0.2 \
  --output-jsonl data/manual-notes.jsonl
```

Manual JSON/JSONL accepts these fields:

- `title` or `headline`
- `content`, `summary`, or `notes`
- `source`
- `publisher`
- `url` or `link`
- `date` or `published_at`
- `symbols`
- `tags`
- `sentiment` from `-1.0` to `1.0`
- `trust_tier` (retained only as a claimed audit label; manual input is always normalized to `user_supplied` and monitor-only)

For subscriber-only articles, store your own short summary and URL rather than full paywalled text unless you have a separate right to retain the text.

## Operating Rules

- Keep raw source evidence separate from derived `news.analysis`.
- Treat every collected news item as monitor-only in the deterministic layer. Social sources remain `social_chatter` and are particularly manipulation-prone.
- Treat Telegram as a messaging source. Separate official channels, broker research, analyst commentary, and unverified chatter through reviewed structured metadata. Unverified channels stay disabled.
- Require issuer relevance and a publication timestamp no later than the decision time before an item enters event monitoring. Missing or future timestamps block historical use.
- Do not count exact/near-title cross-posts or syndicated copies as independent confirmation.
- Source-driven discovery defaults to `--min-sources 2 --min-trusted-sources 1`. Treat `single_source`, `social_only`, `no_trusted_source`, and `instrument_unverified` quality flags as gating items, not conclusions.
- Treat `theme_mismatch` as a discovery rejection unless the user asks to widen the theme.
- Treat SEC acceptance timestamps and versioned company/Fed RSS entries as source claims useful for routing, not authenticated provenance. Reverify official events directly for qualitative specialist review; deterministic direction remains zero.
- Treat missing API keys or source failures as coverage limits, not bearish facts.
- Prefer registry updates for official RSS feeds. Add code only when a source needs a genuinely different protocol.

See [financial-agent-audit.md](financial-agent-audit.md) for the evidence behind these controls and the remaining origin-provenance, bot/manipulation, and point-in-time roadmap.
