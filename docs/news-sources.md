# News Source Expansion Guide

This project supports supplemental news inputs beyond EODHD. The implementation borrows the practical source set from TradingAgents and normalizes every source into the same article schema consumed by [stocksnet/news.py](/Users/hyeon/projects/stocksnet/stocksnet/news.py).

## Source Coverage

Built-in adapters:

- `eodhd`: EODHD `/news` and `/sentiments`.
- `alpha_vantage`: Alpha Vantage `NEWS_SENTIMENT`; requires `ALPHA_VANTAGE_API_KEY`.
- `yfinance`: Yahoo/yfinance news when the optional `yfinance` package is installed.
- `stocktwits`: public StockTwits symbol stream.
- `reddit`: public Reddit search JSON with RSS fallback for configured finance subreddits.
- `gdelt`: public GDELT DOC 2.0 article search.
- `sec`: SEC company ticker mapping plus `data.sec.gov/submissions`.
- `rss`: official RSS feeds from [config/news_sources.json](/Users/hyeon/projects/stocksnet/config/news_sources.json).

The default registry includes NVIDIA Newsroom, NVIDIA Blog, Apple Newsroom, and Federal Reserve RSS feeds. Add company official feeds there instead of writing one-off collectors.

## Commands

List configured sources:

```bash
uv run python scripts/news_sources.py list-sources
```

Fetch a supplemental bundle:

```bash
uv run python scripts/news_sources.py fetch NVDA.US \
  --sources alpha_vantage stocktwits reddit gdelt sec rss \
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
  --fetch-news-sources stocktwits reddit gdelt sec rss \
  --manual-news-json data/manual-notes.jsonl
```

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
- `trust_tier`

For subscriber-only articles, store your own short summary and URL rather than full paywalled text unless you have a separate right to retain the text.

## Operating Rules

- Keep raw source evidence separate from derived `news.analysis`.
- Treat social sources as `social_chatter`; they can affect risk awareness but should not dominate sizing.
- Treat SEC/company/Fed RSS as `primary_official`.
- Treat missing API keys or source failures as coverage limits, not bearish facts.
- Prefer registry updates for official RSS feeds. Add code only when a source needs a genuinely different protocol.
