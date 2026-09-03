# Financial Agent Audit — 2026-09-02, revised 2026-09-04

## Executive verdict

`stocksnet` is a useful investment research assistant with a deterministic, non-executable portfolio-rebalancing calculator; it is not a validated asset-management or trading engine. Its strongest surfaces are shared evidence collection, specialist role separation, data-quality and red-team review, deterministic feasibility checks, order prohibition, retained run artifacts, and mandatory human approval. Before this audit, deterministic scoring could nevertheless turn missing data and risk objections into `Sell/exit`; this made action-level output unsafe.

The safety remediation keeps every single-security `scripts/advisor.py` packet at `research_only / NO_TRADE`, separates evidence direction from quality and portfolio constraints, filters price/technical/macro observations by the full decision timestamp, recomputes news from raw articles, and makes every deterministic news item monitor-only pending authenticated provenance. The follow-up rebalancing remediation adds natural-language `rebalance-consult` routing, normalized portfolio schema v1.3, typed per-run policies, and a separate deterministic quantity-step feasibility calculator.

This does not establish alpha or execution fitness. A validated result may show quantity-step-aligned adjustments as an `ADVISORY_SCENARIO`, but it remains non-executable, discloses its targets for human review, and cannot be treated as an order or performance claim.

## Methodology comparison

Role-based debate resembles [TradingAgents](https://arxiv.org/abs/2412.20138); multimodal tools and reflection/memory appear in [FinAgent](https://arxiv.org/abs/2402.18485) and [FinMem](https://arxiv.org/abs/2311.13743). These papers are useful design references, not production validation. A later audit of 77 financial-agent studies found that, in its primary closed-loop subset, time-consistent splits, explicit costs, and survivorship handling were rarely reported and no study reached its highest reproducibility tier. [Agentic Trading audit](https://arxiv.org/abs/2605.19337)

More demanding evaluation designs now emphasize point-in-time availability, frozen evidence, deterministic constraint critics, cost sensitivity, contamination checks, and constraint-adherence artifacts. [OpenPM](https://arxiv.org/abs/2608.09988) KTD-Fin further reports that leakage-controlled LLM returns can be largely explained by passive market and style exposures rather than persistent stock-selection alpha. [KTD-Fin](https://arxiv.org/abs/2605.28359)

| Control | Current state after P0 remediation | Assessment |
|---|---|---|
| Specialist roles and adversarial review | Shared evidence; Stage-1 current-exposure/research challenge; versioned CIO draft; Stage-2 exact-revision `ACCEPT`/`REVISE`/`BLOCK` by both portfolio risk and red team; no majority-vote rule | Good research architecture; orchestration status is disclosed rather than cryptographically attested |
| Human and execution boundary | No order endpoints; single-security research stays `NO_TRADE`; rebalancing output is `non_executable=true`, `execution_authorized=false`, `orders_submitted=false`, and `requires_human_approval=true` | Strong |
| Direction vs data quality | Missing/failure, red-team objections, and concentration no longer contribute bearish alpha | Remediated P0 |
| Technical timestamps | Latest observation selected by timestamp, independent of array order | Remediated P0 |
| News entity/provenance | Query/vendor tags alone are insufficient; raw articles are rescored; all deterministic news direction is disabled because SEC/RSS labels and hostnames are not authenticated identity | Safe monitoring default; signed provenance envelopes and origin graphs still incomplete |
| Telegram registry | Unverified channels explicitly disabled; structured verification fields required before enablement | Safe default; source review still required |
| Portfolio currency and denominator | Decimal common-currency schema v1.3 preserves quantity and sourced reference price; market/currency identity, portfolio/retrieval/FX/decision times, five-minute retrieval, fifteen-minute decision-age and two-minute FX synchronization limits, reconciliation, and owner-only output are enforced | Structural integrity only and explicitly not point-in-time certified; quote entitlement and valuation lineage remain missing. Cash and external assets or liabilities are deliberately outside the operator-defined listed-securities sleeve |
| Point-in-time evidence | News future/missing-date gate, standalone retrieval disclosure, and portfolio retrieval/synchronization checks exist | Critical gap remains for authenticated universal `available_at`, vintage, retrieval time, and content hash envelopes |
| Portfolio policy and feasibility | Typed v1.0 user-approved or disclosed per-run assumption policy; explicit self-financing; required residual and post-rounding target-deviation tolerances; bounded decimal-string quantity steps; decision-relative price/FX freshness; quote-derived planning NAV; separate strict-schema identity observations for additions; exact fractional liquidation; no oversell; every-status planning snapshot; policy provenance separated from engine safety limits | Suitable for a constrained advisory scenario, not portfolio optimization or execution; identity checks are structural and do not authenticate providers or listings |
| Portfolio risk model | Concentration observations are separated from alpha; every numeric assumption must be disclosed; missing ETF look-through can freeze affected exposure rather than stopping unrelated analysis | Critical gap remains for durable policy governance, materially complete ETF look-through, factors, covariance, and CVaR/stress |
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
- A source failure means unknown coverage, never no adverse event. A supplemental-source 429 limits confidence and coverage; it does not by itself invalidate an otherwise verifiable rebalance scenario.
- Unverified Telegram channels remain disabled. Enabling one requires a structured registry object with reviewed ownership, trust tier, non-future review date no more than one year old, entity scope, and independence group.
- Social bursts in small or illiquid securities should escalate manipulation/liquidity review, not create a buy signal.

## Operating cadence

Do not run the full agent society at every market open for a long-horizon portfolio. Opening gaps, price discovery, asynchronous KR/US sessions, and repeated narratives create more noise than decision value.

Use layered oversight:

1. **Daily exception monitor:** read-only, preferably after a completed relevant session. Check freshness/failures, official filings and issuer events, market warnings/halts, abnormal gaps or drawdowns, and FX/NAV integrity. Policy-breach checks remain disabled until the user approves typed bands and the project has deterministic previous-state comparison. No verified trigger means `NO_ACTION / MONITOR_ONLY`.
2. **Opening-risk check, only when needed:** check stale quotes, halts, spreads, gaps, and unreviewed events. Do not set new strategic weights at the opening auction.
3. **Monthly drift review:** reconcile the listed-securities sleeve in a common currency and compare it with stored or user-approved target bands. Without them, a literal drift comparison is unavailable; if the user's real intent is a recommendation, offer or route to `rebalance-consult`, disclose a per-run `agent_assumption`, and do not save it as policy.
4. **Quarterly full review:** run the complete shared-evidence specialist/CIO workflow, including fundamentals, valuation, macro, ETF look-through, and risk/stress review.
5. **Event-driven escalation:** earnings/guidance, material filings or regulation, a halt, abnormal drawdown, policy breach, or data-integrity incident.

Threshold monitoring is compatible with long-term investing because observation can be frequent while trading remains conditional. Vanguard's research distinguishes calendar, threshold, and combined rules; its cost modeling is a methodological reference but is outside this operator's current small-portfolio mandate. [Vanguard rational rebalancing](https://corporate.vanguard.com/content/dam/corp/research/pdf/rational_rebalancing_analytical_approach_to_multiasset_portfolio_rebalancing.pdf)

No universal durable band is hard-coded here. Absolute/relative drift bands, single-name and sleeve limits, drawdown tolerance, benchmark, and currency policy should be approved by the user for ongoing monitoring. A one-off `rebalance-consult` may instead use fully disclosed numeric `agent_assumption` targets and limits that expire with the run.

## Scheduling boundary

The repository `$stocksnet-portfolio-oversight` skill implements the mode and gate rules above and travels with the project under `.agents/skills/`. No automation was created in this audit. The one-run policy and feasibility calculator does not make recurring rebalancing safe: before enabling automated breach checks, add a stored user-approved policy, deterministic previous-state comparison, market-calendar handling, and duplicate-alert suppression. Until then, a schedule may only return `NO_ACTION / MONITOR_ONLY` or report an official material event/data failure. When scheduling is explicitly requested, test its prompt manually, run with narrow read-only access, and notify on exceptions instead of generating a fresh rebalance proposal each day. Local scheduled work requires the desktop application and machine to remain available. [OpenAI scheduled tasks documentation](https://learn.chatgpt.com/docs/automations)

Suggested task prompt, not an active schedule:

```text
Use $stocksnet-portfolio-oversight in daily-monitor mode for the current stocksnet repository root. Perform read-only exception monitoring only. Never place or prepare orders. Escalate only on a predefined policy breach, directly reverified official material event, abnormal market condition, or data-integrity failure; otherwise return NO_ACTION / MONITOR_ONLY. Keep every deterministic news item non-directional and require human approval for every portfolio action.
```

## Remaining roadmap

P0 completed here:

- Single-security research-only action gate; no deterministic Buy/Sell/exit or sizing in `scripts/advisor.py`.
- Latest-by-timestamp technical selection and regression tests.
- Raw-news recomputation; universal deterministic-news direction block; issuer/date monitoring gates; event boundary matching; and duplicate reduction.
- Word-weight request window capped to the provider's 100-day limit.
- Mixed-currency listed-securities normalization v1.3 with quantities, provenance-bearing reference prices, explicit decision/portfolio/retrieval/FX timestamps, fixed synchronization bounds, FX source, and point-in-time disclaimer.
- Pre-cost-only valuation policy plus structural revalidation of normalized ticker, timestamp, source-field, currency/FX, total, source-total, and weight invariants before any observed sleeve weight is displayed.
- Natural-language explanation/current-action/scheduling routing; a Stage-1 → versioned CIO draft → dual Stage-2 acceptance loop; and a typed-policy, bounded quantity-step feasibility calculator with separate addition-identity evidence, residual/target-deviation gates, every-status planning snapshots, and `ADVISORY_SCENARIO`, `NO_ACTION`, or null-quantity `RECOMMENDATION_NOT_GENERATED` results without broker APIs.
- Token stdout suppression plus owner-only token, Telegram-session, and normalized-portfolio file permissions.
- Unverified Telegram channels disabled and fail-closed unless enabled ownership, review date, and independence group all pass.

Next priorities:

1. Add an authenticated universal evidence envelope: `event_time`, `available_at`, `retrieved_at`, provider vintage/revision, source identity, request/response hashes, and `content_hash`; only then reconsider deterministic news direction and point-in-time certification.
2. Add durable policy lifecycle controls: explicit approval/versioning, expiry, overrides, materially complete ETF look-through, and independent validation beyond the current per-run policy schema.
3. Build frozen walk-forward and live paper-portfolio evaluation against passive, 1/N, current-portfolio, and simple threshold baselines. Add cost sensitivity only if the operator later expands the mandate.
4. Add common-currency factor/covariance risk, marginal contribution, scenario stress and CVaR, plus performance attribution.
5. Calibrate confidence against outcomes and force abstention when calibration or data-quality thresholds fail.
6. Add model/prompt/data hashes, human override reasons, incident records, and post-decision outcome monitoring.
7. Add a deterministic daily-trigger engine with prior-state diffs, exchange calendars/session completion, alert deduplication, and user-approved policy bands before activating recurring monitoring.

Until those controls pass independent validation, label the system **research assistant / risk monitor with a non-executable rebalance calculator**, never **autonomous asset manager**.
