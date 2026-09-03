# Toss Securities Open API Agent Guide

This project contains a read-only CLI wrapper for the Toss Securities Open API:

```bash
uv run python scripts/toss_invest.py --format json <command>
```

Use JSON output for agent workflows. The CLI reads credentials from the project `.env`:

Redirect private portfolio JSON to an ignored local artifact instead of exposing it in a chat or terminal transcript. Because `toss_invest.py` currently prints JSON rather than accepting an output path, set an owner-only umask before shell redirection:

```bash
umask 077
run_dir="data/advisory-runs/example-rebalance"
mkdir -p "$run_dir"
uv run python scripts/toss_invest.py --format json portfolio --with-market-data > "$run_dir/portfolio.raw.json"
```

HTTP error handling suppresses response bodies and ambiguous-account identifiers; only status, safe rate-limit/request headers, and an API error code may be logged.

```dotenv
TOSS_API_KEY=...
TOSS_SECRET_TOKEN=...
# Optional when there are multiple accounts:
TOSS_ACCOUNT_SEQ=1
```

Do not print `.env` or token cache contents. Access tokens are cached in `.cache/toss_invest_token.json` because Toss invalidates the previous access token when a new one is issued for the same client.

The CLI uses a local file lock around token refresh and retries once on `invalid-token`. This matters because Toss allows only one active access token per client. Avoid launching many independent API-fetching processes in parallel; if parallelism is needed, prefer one process that batches symbols through endpoints such as `/api/v1/prices?symbols=...`.

Token validation never prints the access token. `auth-check` (and the backward-compatible `auth-token` alias) returns only a safe success object. The token cache is written atomically with owner-only `0600` permissions.

```bash
uv run python scripts/toss_invest.py --format json auth-check
```

## Source of truth and change policy

- Human docs: https://developers.tossinvest.com/docs
- Agent docs index: https://developers.tossinvest.com/llms.txt
- Overview markdown: https://openapi.tossinvest.com/openapi-docs/overview.md
- Canonical OpenAPI JSON: https://openapi.tossinvest.com/openapi-docs/latest/openapi.json

Treat the canonical OpenAPI JSON as authoritative. This Markdown file is an operational guide, not the final API contract. When behavior, fields, errors, or endpoints appear inconsistent, fetch the latest OpenAPI JSON before editing code or making assumptions.

Base URL: `https://openapi.tossinvest.com`

Auth: `POST /oauth2/token` with OAuth2 Client Credentials Grant. All API calls except token issuance require `Authorization: Bearer <access_token>`.

Account, asset, and order-related APIs also require `X-Tossinvest-Account: <accountSeq>`. Get `accountSeq` from `GET /api/v1/accounts`.

## API change playbook

Use this process whenever an API call starts failing unexpectedly, the official docs mention a newer version, new advisory features are being added, or response shapes no longer match this guide.

1. Fetch the current official specs:

```bash
mkdir -p .cache/toss-openapi
curl -fsSL https://developers.tossinvest.com/llms.txt -o .cache/toss-openapi/llms.txt
curl -fsSL https://openapi.tossinvest.com/openapi-docs/overview.md -o .cache/toss-openapi/overview.md
curl -fsSL https://openapi.tossinvest.com/openapi-docs/latest/openapi.json -o .cache/toss-openapi/openapi.json
```

2. Check version, servers, auth, and available operations:

```bash
jq '{openapi, info, servers, security}' .cache/toss-openapi/openapi.json
jq -r '.paths | to_entries[] | .key as $path | .value | to_entries[] | [.key, $path, (.value.operationId // ""), (.value.summary // "")] | @tsv' .cache/toss-openapi/openapi.json
```

3. Inspect parameters for the endpoints used by this CLI:

```bash
jq '.paths["/oauth2/token"].post.requestBody' .cache/toss-openapi/openapi.json
jq '.paths["/api/v1/accounts"].get.parameters // []' .cache/toss-openapi/openapi.json
jq '.paths["/api/v1/holdings"].get.parameters // []' .cache/toss-openapi/openapi.json
jq '.paths["/api/v1/prices"].get.parameters // []' .cache/toss-openapi/openapi.json
jq '.paths["/api/v1/stocks"].get.parameters // []' .cache/toss-openapi/openapi.json
```

4. Inspect response schemas for portfolio and market-data joins:

```bash
jq '.components.schemas.Account' .cache/toss-openapi/openapi.json
jq '.components.schemas.HoldingsOverview' .cache/toss-openapi/openapi.json
jq '.components.schemas.HoldingsItem' .cache/toss-openapi/openapi.json
jq '.components.schemas.PriceResponse' .cache/toss-openapi/openapi.json
jq '.components.schemas.StockInfo' .cache/toss-openapi/openapi.json
jq '.components.schemas.StockWarning' .cache/toss-openapi/openapi.json
```

5. Update [scripts/toss_invest.py](../scripts/toss_invest.py) only where the current OpenAPI requires it. Keep the CLI read-only; order support is outside this repository even when a user requests a portfolio adjustment. Prefer `raw-get` for newly added read-only GET endpoints before adding a dedicated subcommand.

6. Update this guide when command names, required parameters, response shapes, rate-limit behavior, or error handling change. Do not copy large OpenAPI fragments into this file; keep stable operational instructions and point to the official JSON for exact schemas.

7. Verify without exposing private account details:

```bash
uv run ruff check .
uv run python -m py_compile scripts/toss_invest.py
uv run python scripts/toss_invest.py --help
uv run python scripts/toss_invest.py --format json prices 005930 | jq '{count:(.result|length), hasPrice:(.result[0].lastPrice != null)}'
uv run python scripts/toss_invest.py --format json portfolio --with-market-data | jq '{holdingItemCount:(.holdings.items|length), priceCount:((.prices // [])|length), stockInfoCount:((.stocks // [])|length)}'
```

8. If official docs are unreachable, do not guess new contracts. Use the existing CLI behavior, report the doc fetch failure, and retry later.

## Compatibility rules for agents

- Parse JSON defensively. Unknown fields are allowed and should be preserved when passing data onward.
- Treat enum values as open sets. If a new `market`, `securityType`, `status`, `warningType`, or `accountType` appears, do not fail only because the value is unfamiliar.
- Use `.get(...)`, null checks, or equivalent when reading optional fields such as `timestamp`, `koreanMarketDetail`, warning dates, `usd`, and cost fields.
- Do not depend on table output. Use `--format json` for all automation.
- Do not read `.cache/toss_invest_token.json` directly. It is an implementation detail.
- Do not run token issuance in separate custom scripts. Use this CLI so file locking and invalid-token retry behavior are preserved.
- Be conservative with polling. Stock info changes slowly; prefer caching within an advisory run. Market data can be fresher but still must respect rate-limit headers.
- Keep investment advisory logic separate from API transport. The CLI should fetch and normalize data; portfolio interpretation should live in separate modules or prompts.
- A supplemental endpoint failure or 429 is a data-quality limit, not proof that no warning or event exists. Preserve the failure for specialist review and avoid duplicate refetching.

## Rebalancing data handoff

For a `rebalance-consult` run, this CLI supplies read-only holdings and market-data input; it never creates a broker order. Normalize the raw payload with `scripts/portfolio.py` schema v1.3 so each usable holding preserves quantity and a complete `/prices` reference price with amount, currency, timestamp, and source. Missing quote fields are not inferred from a separate holding observation. `scripts/advisor.py` remains single-security research-only, while only `scripts/rebalance.py plan` may calculate non-executable, quantity-step-aligned adjustments from a Stage-2-accepted typed policy. Policy v1.0 requires explicit `selfFinancing=true` and decimal-string `maxResidualWeight` plus `maxTargetDeviationWeight`. The calculator recomputes planning values from quantity times the base-currency reference price and preserves broker-normalized values separately. Policy `quantityStep` defaults to one share; when supplied it must be a bounded decimal string, and a smaller step requires confirmed instrument/account support. Positive additions also require a separate strict-schema `--instrument-identities-json` observation; structural acceptance does not authenticate its provider or listing.

Research evidence can be collected before specialist review. Stage 1 reviews current exposure and research conclusions before the CIO creates a versioned policy draft; Stage 2 requires both portfolio-risk and red-team acceptance of the same allocation-semantic revision. Immediately before the deterministic plan, fetch the portfolio again and re-normalize holdings, prices, and FX: a long review can exceed the normalizer's fifteen-minute decision window. Late-bind only the refreshed planning snapshot's `decisionAsOf`; another policy change repeats Stage 2. Save raw, normalized, policy, identity, and scenario artifacts only under an ignored owner-only directory initialized with `umask 077`.

## Agent recipes

Get available accounts:

```bash
uv run python scripts/toss_invest.py --format json accounts
```

Get current account portfolio. If there is exactly one account, the CLI auto-selects it. Otherwise pass `--account` or set `TOSS_ACCOUNT_SEQ`.

```bash
uv run python scripts/toss_invest.py --format json portfolio --with-market-data
```

Get portfolio plus buy warnings for every held symbol:

```bash
uv run python scripts/toss_invest.py --format json portfolio --with-market-data --include-warnings
```

Get holdings for a specific account:

```bash
uv run python scripts/toss_invest.py --format json holdings --account 1
```

Get one holding only:

```bash
uv run python scripts/toss_invest.py --format json holdings --account 1 --symbol 005930
```

Get stock master data and current price for symbols:

```bash
uv run python scripts/toss_invest.py --format json quote 005930 AAPL
```

Get prices only:

```bash
uv run python scripts/toss_invest.py --format json prices 005930,AAPL
```

Get stock master data only:

```bash
uv run python scripts/toss_invest.py --format json stocks 005930 AAPL
```

Get warnings for a symbol:

```bash
uv run python scripts/toss_invest.py --format json warnings 005930
```

Get orderbook, trades, or candles:

```bash
uv run python scripts/toss_invest.py --format json orderbook 005930
uv run python scripts/toss_invest.py --format json trades 005930 --count 20
uv run python scripts/toss_invest.py --format json candles 005930 --interval 1d --count 30
```

Call another read-only GET endpoint:

```bash
uv run python scripts/toss_invest.py --format json raw-get /api/v1/exchange-rate --query baseCurrency=USD --query quoteCurrency=KRW
uv run python scripts/toss_invest.py --format json raw-get /api/v1/market-calendar/KR --query date=2026-06-13
```

## Important response shapes

Most Toss API responses are wrapped as:

```json
{
  "result": {}
}
```

Portfolio command output is normalized by the local CLI:

```json
{
  "accountSeq": "1",
  "holdings": {
    "totalPurchaseAmount": {},
    "marketValue": {},
    "profitLoss": {},
    "dailyProfitLoss": {},
    "items": []
  },
  "prices": [],
  "stocks": [],
  "warnings": {}
}
```

Common holding item fields:

- `symbol`: KRX 6-digit code or US ticker
- `name`: stock name
- `marketCountry`: `KR` or `US`
- `currency`: `KRW` or `USD`
- `quantity`: decimal string
- `lastPrice`: current/last price in `currency`
- `averagePurchasePrice`: average purchase price in `currency`
- `marketValue.purchaseAmount`: principal in trading currency
- `marketValue.amount`: market value before cost in trading currency
- `marketValue.amountAfterCost`: market value after estimated cost
- `profitLoss.amount`, `profitLoss.rate`: P/L before cost
- `profitLoss.amountAfterCost`, `profitLoss.rateAfterCost`: P/L after cost

Stock info fields to join by `symbol`:

- `name`, `englishName`, `isinCode`
- `market`: `KOSPI`, `KOSDAQ`, `NYSE`, `NASDAQ`, `AMEX`, `KR_ETC`, `US_ETC`
- `securityType`
- `status`: `SCHEDULED`, `ACTIVE`, `DELISTED`
- `currency`
- `sharesOutstanding`
- `koreanMarketDetail`

Price fields:

- `symbol`
- `timestamp`
- `lastPrice`
- `currency`

## Rate limits and errors

Respect `429` responses. The API returns rate limit headers including:

- `X-RateLimit-Limit`
- `X-RateLimit-Remaining`
- `X-RateLimit-Reset`
- `Retry-After`

On errors, the CLI prints HTTP status, relevant headers, and the Toss error body to stderr. Error responses typically include:

```json
{
  "error": {
    "requestId": "...",
    "code": "invalid-request",
    "message": "...",
    "data": {}
  }
}
```

If token issuance fails with:

```json
{
  "error": "access_denied",
  "error_description": "IP address not allowed"
}
```

the current machine's public IP is not registered in the Toss Securities Open API allowlist. Do not retry in a tight loop. Ask the user to allow this execution IP in Toss Securities WTS Open API settings.

## Safety boundary

This local CLI intentionally exposes only read-only GET workflows plus token issuance. It does not create, stage, export, modify, or cancel orders. Broker order support is outside this repository and must never be inferred from an advisory or rebalancing request.
