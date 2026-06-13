# Federal Reserve / FRED Agent Guide

This project contains a read-only Federal Reserve and FRED CLI:

```bash
uv run python scripts/fed.py <command>
```

Use JSON output for agents. FRED series calls require:

```dotenv
FRED_API_KEY=...
```

Do not print `.env` or API keys.

## Official Sources

- FRED API documentation: https://fred.stlouisfed.org/docs/api/fred/
- FRED observations endpoint: https://fred.stlouisfed.org/docs/api/fred/series_observations.html
- Federal Reserve FOMC calendars: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
- Federal Reserve RSS feeds: https://www.federalreserve.gov/feeds/

FRED is the primary source for quantitative time series. The Federal Reserve
Board website is the primary source for FOMC statements, minutes,
implementation notes, SEP materials, and press conference transcripts.

## Commands

Fetch FRED observations:

```bash
uv run python scripts/fed.py fred-series FEDFUNDS DGS2 DGS10 T10Y2Y --from 2024-01-01
```

Use realtime/vintage parameters when doing historical-as-of analysis:

```bash
uv run python scripts/fed.py fred-series DGS10 --from 2024-01-01 --to 2024-12-31 --realtime-start 2024-12-31 --realtime-end 2024-12-31
```

List FOMC meeting pages:

```bash
uv run python scripts/fed.py fomc-calendar --year 2026
```

List official FOMC documents:

```bash
uv run python scripts/fed.py fomc-docs --year 2026
```

Include document text and SHA-256 hashes:

```bash
uv run python scripts/fed.py fomc-docs --year 2026 --include-text --limit 10
```

Fetch the Federal Reserve monetary policy RSS feed:

```bash
uv run python scripts/fed.py rss --feed monetary --limit 20
```

Build a Fed/FRED dossier for the macro agent:

```bash
uv run python scripts/fed.py fed-dossier --as-of 2026-06-13 --from 2025-06-13 --year 2026
```

Use it in the advisory CLI:

```bash
uv run python scripts/advisor.py analyze AAPL.US \
  --fetch-eodhd \
  --fetch-fed \
  --fed-year 2026
```

Or pass a saved dossier:

```bash
uv run python scripts/advisor.py analyze AAPL.US \
  --dossier-json eodhd-dossier.json \
  --fed-json fed-dossier.json
```

## Default FRED Series

`fed-dossier` defaults to:

- `FEDFUNDS`: Effective Federal Funds Rate
- `DFF`: Daily effective federal funds rate
- `DFEDTARU`, `DFEDTARL`: Fed target range bounds
- `SOFR`: Secured Overnight Financing Rate
- `DGS2`, `DGS10`, `T10Y2Y`: Treasury curve level and slope
- `T10YIE`: 10-year breakeven inflation
- `WALCL`: Fed balance sheet
- `RRPONTSYD`: Overnight reverse repo
- `CPIAUCSL`, `PCEPI`, `PCEPILFE`: inflation
- `UNRATE`, `PAYEMS`: labor market
- `GDPC1`: real GDP

## Quant Usage

Use Fed/FRED as the macro policy source of truth:

- Fed target range and SOFR: policy stance and money-market regime
- Treasury curve: discount-rate and recession-risk proxy
- Breakevens and inflation series: inflation pressure
- Labor and GDP: growth side of the Fed mandate
- Balance sheet and reverse repo: liquidity conditions
- FOMC statements/minutes: official policy reaction function
- RSS feed: release monitoring

For backtests, avoid using revised latest macro data as if it were known in the
past. Prefer `realtime_start` / `realtime_end` or a dedicated ALFRED vintage
workflow where available.
