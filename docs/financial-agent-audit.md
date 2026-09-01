# Financial Agent Audit — 2026-09-02

## Executive verdict

`stocksnet` is a useful read-only investment research assistant, not a validated asset-management or trading engine. Its strongest surfaces are shared evidence collection, specialist role separation, data-quality and red-team review, order prohibition, retained run artifacts, and mandatory human approval. Before this audit, deterministic scoring could nevertheless turn missing data and risk objections into `Sell/exit`; this made action-level output unsafe.

The safety remediation in this audit changes the deterministic layer to `research_only / NO_TRADE`, separates evidence direction from quality and portfolio constraints, filters price/technical/macro observations by the full decision timestamp, recomputes news from raw articles, makes every deterministic news item monitor-only pending authenticated provenance, and blocks mixed-currency sizing without explicit synchronized timestamps and a validated listed-securities denominator.

This does not establish alpha or execution fitness. Exact allocations, orders, or performance claims remain blocked.

## Methodology comparison

Role-based debate resembles [TradingAgents](https://arxiv.org/abs/2412.20138); multimodal tools and reflection/memory appear in [FinAgent](https://arxiv.org/abs/2402.18485) and [FinMem](https://arxiv.org/abs/2311.13743). These papers are useful design references, not production validation. A later audit of 77 financial-agent studies found that, in its primary closed-loop subset, time-consistent splits, explicit costs, and survivorship handling were rarely reported and no study reached its highest reproducibility tier. [Agentic Trading audit](https://arxiv.org/abs/2605.19337)

More demanding evaluation designs now emphasize point-in-time availability, frozen evidence, deterministic constraint critics, cost sensitivity, contamination checks, and constraint-adherence artifacts. [OpenPM](https://arxiv.org/abs/2608.09988) KTD-Fin further reports that leakage-controlled LLM returns can be largely explained by passive market and style exposures rather than persistent stock-selection alpha. [KTD-Fin](https://arxiv.org/abs/2605.28359)

| Control | Current state after P0 remediation | Assessment |
|---|---|---|
| Specialist roles and adversarial review | Shared evidence, role definitions, red team, CIO, no majority-vote rule | Good research architecture |
| Human and execution boundary | No order endpoints in advisory flow; `requires_human_approval=true`; deterministic `NO_TRADE` | Strong |
| Direction vs data quality | Missing/failure, red-team objections, and concentration no longer contribute bearish alpha | Remediated P0 |
| Technical timestamps | Latest observation selected by timestamp, independent of array order | Remediated P0 |
| News entity/provenance | Query/vendor tags alone are insufficient; raw articles are rescored; all deterministic news direction is disabled because SEC/RSS labels and hostnames are not authenticated identity | Safe monitoring default; signed provenance envelopes and origin graphs still incomplete |
| Telegram registry | Unverified channels explicitly disabled; structured verification fields required before enablement | Safe default; source review still required |
| Portfolio currency and denominator | Decimal common-currency normalization, market/currency identity, portfolio/retrieval/FX/decision times, five-minute retrieval, fifteen-minute decision-age and two-minute FX synchronization limits, reconciliation, and owner-only output added | Research arithmetic only and explicitly not point-in-time certified; quote entitlement and valuation lineage remain missing. Cash and external assets or liabilities are deliberately outside the operator-defined listed-securities sleeve |
| Point-in-time evidence | News future/missing-date gate, standalone retrieval disclosure, and portfolio retrieval/synchronization checks exist | Critical gap remains for authenticated universal `available_at`, vintage, retrieval time, and content hash envelopes |
| Portfolio risk model | Concentration observations are separated from alpha; no unapproved 8%/15% limits are inferred | Critical gap remains for user-approved bands, materially relevant ETF look-through, factors, covariance, and CVaR/stress |
| Taxes and transaction costs | Explicitly outside the current small-portfolio mandate | Deferred scope, not a blocker; reconsider before the mandate grows or turnover becomes material |
| Evaluation and calibration | Unit/regression tests exist; no frozen walk-forward, paper portfolio, passive/1-N benchmark, attribution, or confidence calibration | Critical gap |
| Governance | Agent prompts, artifacts, source status, and this audit are versioned | Needs model/prompt/data hashes, outcome monitoring, overrides, and incident log |

NIST frames governance, third-party data risk, human/AI responsibility, testing, evaluation, verification, and validation as lifecycle controls rather than one-time checks. [NIST AI RMF](https://www.nist.gov/itl/ai-risk-management-framework) FINRA similarly calls out model risk, data integrity, reliability, accuracy, and supervision when GenAI is used in securities workflows. [FINRA Regulatory Notice 24-09](https://www.finra.org/rules-guidance/notices/24-09)

## Alternative-data policy

Telegram, Reddit, and StockTwits can be useful sensors for attention spikes, rumor existence, crowding, liquidity stress, and manipulation risk. They are not issuer facts or valuation evidence. FINRA notes both potential informational benefits and risks from anonymity, rapid dissemination, pump-and-dump activity, impersonation, coordinated misinformation, and language/sarcasm limitations. [FINRA social-media risk review](https://www.finra.org/rules-guidance/key-topics/fintech/report/social-media-influenced-investing/benefits-risks)

Project rules after this audit:

- Every deterministic news item has zero directional weight until ingestion produces an authenticated provenance envelope. SEC/RSS source IDs, URL hosts, registry records, and caller booleans are claims, not proof.
- Issuer relevance and a publication timestamp not after the decision time are still required for the monitoring queue.
- Cross-posts and syndicated copies are not independent confirmation.
- A source failure means unknown coverage, never no adverse event.
- Unverified Telegram channels remain disabled. Enabling one requires a structured registry object with reviewed ownership, trust tier, non-future review date no more than one year old, entity scope, and independence group.
- Social bursts in small or illiquid securities should escalate manipulation/liquidity review, not create a buy signal.

## Operating cadence

Do not run the full agent society at every market open for a long-horizon portfolio. Opening gaps, price discovery, asynchronous KR/US sessions, and repeated narratives create more noise than decision value.

Use layered oversight:

1. **Daily exception monitor:** read-only, preferably after a completed relevant session. Check freshness/failures, official filings and issuer events, market warnings/halts, abnormal gaps or drawdowns, and FX/NAV integrity. Policy-breach checks remain disabled until the user approves typed bands and the project has deterministic previous-state comparison. No verified trigger means `NO_ACTION / MONITOR_ONLY`.
2. **Opening-risk check, only when needed:** check stale quotes, halts, spreads, gaps, and unreviewed events. Do not set new strategic weights at the opening auction.
3. **Monthly drift review:** reconcile the listed-securities sleeve in a common currency and compare it with user-approved target bands. Without approved targets or bands, return `POLICY_INPUT_REQUIRED` rather than inventing them.
4. **Quarterly full review:** run the complete shared-evidence specialist/CIO workflow, including fundamentals, valuation, macro, ETF look-through, and risk/stress review.
5. **Event-driven escalation:** earnings/guidance, material filings or regulation, a halt, abnormal drawdown, policy breach, or data-integrity incident.

Threshold monitoring is compatible with long-term investing because observation can be frequent while trading remains conditional. Vanguard's research distinguishes calendar, threshold, and combined rules; its cost modeling is a methodological reference but is outside this operator's current small-portfolio mandate. [Vanguard rational rebalancing](https://corporate.vanguard.com/content/dam/corp/research/pdf/rational_rebalancing_analytical_approach_to_multiasset_portfolio_rebalancing.pdf)

No universal band is hard-coded here. Absolute/relative drift bands, single-name and sleeve limits, drawdown tolerance, benchmark, and currency policy must be approved by the user as a listed-securities investment policy.

## Scheduling boundary

The repository `$stocksnet-portfolio-oversight` skill implements the mode and gate rules above and travels with the project under `.agents/skills/`. No automation was created in this audit. Before enabling one, add a typed policy, deterministic trigger/state comparison, market-calendar handling, and duplicate-alert suppression; until then, a schedule may only return `NO_ACTION / MONITOR_ONLY` or report an official material event/data failure. When scheduling is explicitly requested, test its prompt manually, run with narrow read-only access, and notify on exceptions instead of generating a fresh rebalance proposal each day. Local scheduled work requires the desktop application and machine to remain available. [OpenAI scheduled tasks documentation](https://learn.chatgpt.com/docs/automations)

Suggested task prompt, not an active schedule:

```text
Use $stocksnet-portfolio-oversight in daily-monitor mode for the current stocksnet repository root. Perform read-only exception monitoring only. Never place or prepare orders. Escalate only on a predefined policy breach, directly reverified official material event, abnormal market condition, or data-integrity failure; otherwise return NO_ACTION / MONITOR_ONLY. Keep every deterministic news item non-directional and require human approval for every portfolio action.
```

## Remaining roadmap

P0 completed here:

- Research-only action gate; no deterministic Buy/Sell/exit or exact sizing.
- Latest-by-timestamp technical selection and regression tests.
- Raw-news recomputation; universal deterministic-news direction block; issuer/date monitoring gates; event boundary matching; and duplicate reduction.
- Word-weight request window capped to the provider's 100-day limit.
- Mixed-currency listed-securities normalization with explicit decision/portfolio/retrieval/reference-price/FX timestamps, fixed synchronization bounds, FX source, point-in-time disclaimer, and policy/feasibility sizing block.
- Pre-cost-only valuation policy plus structural revalidation of normalized ticker, timestamp, source-field, currency/FX, total, source-total, and weight invariants before any observed sleeve weight is displayed.
- Token stdout suppression plus owner-only token, Telegram-session, and normalized-portfolio file permissions.
- Unverified Telegram channels disabled and fail-closed unless enabled ownership, review date, and independence group all pass.

Next priorities:

1. Add an authenticated universal evidence envelope: `event_time`, `available_at`, `retrieved_at`, provider vintage/revision, source identity, request/response hashes, and `content_hash`; only then reconsider deterministic news direction and point-in-time certification.
2. Add a typed listed-securities investment-policy and deterministic feasibility layer for targets, bands, currency, materially relevant ETF look-through, and risk limits.
3. Build frozen walk-forward and live paper-portfolio evaluation against passive, 1/N, current-portfolio, and simple threshold baselines. Add cost sensitivity only if the operator later expands the mandate.
4. Add common-currency factor/covariance risk, marginal contribution, scenario stress and CVaR, plus performance attribution.
5. Calibrate confidence against outcomes and force abstention when calibration or data-quality thresholds fail.
6. Add model/prompt/data hashes, human override reasons, incident records, and post-decision outcome monitoring.
7. Add a deterministic daily-trigger engine with prior-state diffs, exchange calendars/session completion, alert deduplication, and user-approved policy bands before activating recurring monitoring.

Until those controls pass independent validation, label the system **research assistant / risk monitor**, never **autonomous asset manager**.
