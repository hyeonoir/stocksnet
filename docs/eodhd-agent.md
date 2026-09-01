# EODHD Agent Guide

This project contains a read-only EODHD CLI for investment research:

```bash
uv run python scripts/eodhd.py --format json <command>
```

Use JSON output for agents. The CLI reads the API key from `.env`:

```dotenv
EODHD_API_KEY=...
```

Never print `.env`, API keys, or full account/subscription payloads in chat.

## Source of truth and change policy

- Product/API docs: https://eodhd.com/financial-apis/
- Official OpenAPI repository: https://github.com/EodHistoricalData/EODHD-openapi
- Raw OpenAPI entrypoint: https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/openapi.yaml

Treat the OpenAPI repository as authoritative. This guide is an operating manual, not the final API contract. If a command fails unexpectedly or the response shape differs, fetch the latest OpenAPI files before changing code or assumptions.

Current OpenAPI metadata from the official repo observed during setup:

- OpenAPI: `3.1.0`
- Spec version: `2.0.0`
- Last updated: `2026-02-18`
- Primary server: `https://eodhd.com/api`
- Alternative server: `https://eodhistoricaldata.com/api`
- Auth: query parameter `api_token=...`

## API change playbook

1. Refresh the official spec:

```bash
mkdir -p .cache/eodhd-openapi
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/openapi.yaml -o .cache/eodhd-openapi/openapi.yaml
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/README.md -o .cache/eodhd-openapi/README.md
```

2. Check endpoint inventory:

```bash
rg '^  /' .cache/eodhd-openapi/openapi.yaml
rg 'version:|url:|EODHDQueryKey|api_token' .cache/eodhd-openapi/openapi.yaml
```

3. For a changed endpoint, fetch the path file from GitHub and inspect parameters:

```bash
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/paths/eod_ticker.yaml
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/paths/fundamentals_ticker.yaml
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/paths/news.yaml
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/paths/sentiments.yaml
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/paths/news-word-weights.yaml
curl -fsSL https://raw.githubusercontent.com/EodHistoricalData/EODHD-openapi/main/paths/macro-indicator_country.yaml
```

4. Prefer `raw-get` for newly added read-only endpoints before adding a dedicated command:

```bash
uv run python scripts/eodhd.py raw-get /new-endpoint --query key=value
```

5. Update [scripts/eodhd.py](../scripts/eodhd.py) when the API contract changes. Keep it read-only unless the user explicitly asks for write/trading actions. Keep advisory logic separate from transport.

6. Update this guide when command names, required parameters, response shapes, rate-limit behavior, or decision-workflow coverage changes.

7. Verify with low-cost, non-private calls:

```bash
uv run ruff check .
uv run python -m py_compile scripts/eodhd.py
uv run python scripts/eodhd.py --help
uv run python scripts/eodhd.py --format json quote AAPL.US | jq '{code:(.[0].code // .code), hasClose:((.[0].close // .close) != null)}'
```

## Core research commands

Search symbols:

```bash
uv run python scripts/eodhd.py search Apple --limit 10
```

Quotes:

```bash
uv run python scripts/eodhd.py quote AAPL.US MSFT.US
uv run python scripts/eodhd.py quote AAPL MSFT --us-delayed
```

Historical prices:

```bash
uv run python scripts/eodhd.py eod AAPL.US --from 2024-01-01 --to 2024-12-31 --period d
uv run python scripts/eodhd.py intraday AAPL.US --interval 5m --from-ts 1719840600 --to-ts 1719864000
```

Fundamentals:

```bash
uv run python scripts/eodhd.py fundamentals AAPL.US
uv run python scripts/eodhd.py fundamentals AAPL.US --filter Highlights
uv run python scripts/eodhd.py fundamentals AAPL.US --filter Financials::Income_Statement::annual
uv run python scripts/eodhd.py fundamentals AAPL.US --v11
```

Corporate actions and ownership behavior:

```bash
uv run python scripts/eodhd.py corporate-actions AAPL.US --from 2023-01-01
uv run python scripts/eodhd.py raw-get /insider-transactions --query code=AAPL.US --query limit=100
```

News and sentiment:

```bash
uv run python scripts/eodhd.py news --symbol AAPL.US --limit 20
uv run python scripts/eodhd.py news --tag earnings --limit 20
uv run python scripts/eodhd.py sentiment AAPL.US MSFT.US --from 2024-01-01
uv run python scripts/eodhd.py news-weights AAPL.US --from 2024-01-01 --limit 20
uv run python scripts/eodhd.py news-analysis AAPL.US --days 90 --news-limit 50
```

Calendar events:

```bash
uv run python scripts/eodhd.py calendar earnings --symbols AAPL.US MSFT.US --from 2024-01-01 --to 2024-12-31
uv run python scripts/eodhd.py calendar trends --symbols AAPL.US
uv run python scripts/eodhd.py calendar dividends --from 2024-01-01 --to 2024-12-31
```

Macro, economic events, rates, and commodities:

```bash
uv run python scripts/eodhd.py macro USA --indicators gdp_growth_annual inflation_consumer_prices_annual unemployment_total_percent real_interest_rate
uv run python scripts/eodhd.py economic-events --country US --from 2024-01-01 --to 2024-12-31 --limit 100
uv run python scripts/eodhd.py treasury yield --from 2024-01-01 --limit 260
uv run python scripts/eodhd.py treasury real --from 2024-01-01 --limit 260
uv run python scripts/eodhd.py commodity WTI --from 2024-01-01
uv run python scripts/eodhd.py commodity BRENT --from 2024-01-01
```

Technical indicators and screening:

```bash
uv run python scripts/eodhd.py technical AAPL.US --function rsi --period 14 --from 2024-01-01
uv run python scripts/eodhd.py technical AAPL.US --function macd --from 2024-01-01
uv run python scripts/eodhd.py screener --filters '[["market_capitalization",">",10000000000],["sector","=","Technology"]]' --sort market_capitalization.desc --limit 50
```

Investment research bundle:

```bash
uv run python scripts/eodhd.py equity-dossier AAPL.US --days 365
```

The dossier includes:

- Quote and historical EOD OHLCV
- Full fundamentals
- Dividends, splits, historical market cap, insider transactions
- Earnings calendar and earnings trends
- Raw news, sentiment, word weights, and normalized news analysis
- RSI, MACD, SMA, EMA, and volatility by default
- Core macro indicators, US economic events, US Treasury yield curve
- WTI and Brent commodity history by default when macro is included; advisory macro packets summarize latest level and period change

Use `--skip-macro` or reduce limits when API call budget matters.

## News processing contract

`stocksnet.news.analyze_news` converts raw EODHD news into a deterministic packet for agents:

- `article_count_raw` and `article_count_deduped` expose duplicate pressure.
- `monitoring_summary.event_counts` classifies earnings, guidance, analyst rating, legal/regulatory, capital return, M&A, product/supply, management/governance, and macro/geopolitical events. Deterministic `event_counts`, `top_catalysts`, and `top_risks` remain empty while authenticated provenance is unavailable.
- `sentiment_trend` summarizes `/sentiments` with latest, 5-row average, slope, and count, but it and article sentiment have zero deterministic directional impact.
- `word_weights` preserves `/news-word-weights`; if this optional endpoint fails, the error is retained and surfaced as `WORD_WEIGHTS_UNAVAILABLE`.
- `/news-word-weights` accepts at most a 100-day inclusive range. Dossier and advisory builders automatically cap only that optional subrequest to the latest 100 days and record `news.word_weights_window`; the wider price/fundamental dossier lookback is unchanged.
- EODHD and Yahoo news are treated as aggregator transport, not verified editorial provenance. News methodology 2.1 keeps them monitor-only, rejects query/vendor ticker tags as sole issuer evidence, filters future timestamps, and recomputes analysis from raw articles.
- `quality_flags` must constrain confidence. `NO_NEWS_ARTICLES`, `LOW_NEWS_COVERAGE`, and `NO_SENTIMENT_TREND` are not bearish facts by themselves.

The equity dossier stores both raw evidence and derived analysis:

```json
{
  "news": {
    "articles": [],
    "sentiment": {},
    "word_weights": {},
    "analysis": {}
  }
}
```

## Senior quant workflow guidance

Use EODHD data as inputs to a structured research process:

- Price: trend, realized volatility, drawdown, liquidity, gap risk, and regime shifts.
- Fundamentals: revenue growth, margin quality, earnings quality, leverage, dilution, cash conversion, valuation multiples, and analyst revisions.
- Corporate actions: dividend sustainability, split effects, historical market cap path, insider buying/selling context.
- News/sentiment: deduplicate articles, classify catalyst taxonomy, separate article-level impact from aggregate sentiment trend, inspect weighted terms for narrative shift, and cap sizing impact when coverage is thin.
- Macro: inflation, unemployment, GDP growth, real rates, yield curve level/slope, commodity shocks, and country-level risk.
- Calendar: earnings dates, ex-dividend dates, split dates, IPO/supply events, and macro release risk.
- Technicals: use as risk/timing overlays, not as standalone signal proof.
- Cross-check: compare data timestamps, exchange suffixes, currencies, and API entitlement limitations before making recommendations.

## Compatibility rules for agents

- Always include exchange suffixes when possible, e.g. `AAPL.US`.
- Parse JSON defensively. EODHD responses vary by endpoint: arrays, objects, JSON:API-like envelopes, or scalar values for filtered calls.
- Treat enum values and response fields as open sets.
- Use `raw-get` when the official spec adds a new endpoint not yet represented by a command.
- Do not assume all data is real-time; some plans provide delayed data.
- Do not over-poll fundamentals, symbol lists, or slow-moving macro series.
- Respect `429` and `Retry-After`. The script uses request retries, but agents should still avoid tight loops.
- Separate data retrieval from investment advice. Store raw evidence and derived metrics separately.

## Endpoint map by decision area

Price and liquidity:

- `/real-time/{ticker}`
- `/us-quote-delayed`
- `/eod/{ticker}`
- `/intraday/{ticker}`
- `/eod-bulk-last-day/{exchange}`
- `/technical/{ticker}`

Fundamentals and valuation:

- `/fundamentals/{ticker}`
- `/v1.1/fundamentals/{ticker}`
- `/bulk-fundamentals/{EXCHANGE}`
- `/historical-market-cap/{ticker}`
- `/screener`

Events and corporate actions:

- `/calendar/earnings`
- `/calendar/trends`
- `/calendar/dividends`
- `/calendar/ipos`
- `/calendar/splits`
- `/div/{ticker}`
- `/splits/{ticker}`
- `/insider-transactions`
- `/symbol-change-history`

Macro and rates:

- `/macro-indicator/{country}`
- `/economic-events`
- `/ust/yield-rates`
- `/ust/bill-rates`
- `/ust/long-term-rates`
- `/ust/real-yield-rates`
- `/commodities/historical/{code}`

News and sentiment:

- `/news`
- `/sentiments`
- `/news-word-weights`

Universe and identifiers:

- `/search/{query}`
- `/exchanges-list`
- `/exchange-symbol-list/{exchangeCode}`
- `/exchange-details/{EXCHANGE_CODE}`
- `/v2/exchange-details`
- `/id-mapping`
