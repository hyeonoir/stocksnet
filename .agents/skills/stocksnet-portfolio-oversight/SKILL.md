---
name: stocksnet-portfolio-oversight
description: Explain, review, and rebalance this repository's listed-securities portfolio from ordinary Korean or English requests. Use for "what is rebalancing?", monitoring cadence, portfolio health, "what should I buy or sell and how many shares?", drift, and events. It may produce a validated non-executable advisory scenario, but never submits, stages, modifies, or cancels broker orders.
---

# Stocksnet Portfolio Oversight

Operate the current Git repository as a research, risk-oversight, and non-executable portfolio-consultation system. Read `AGENTS.md` and only the documents relevant to the selected mode. Never place, stage, modify, cancel, or export a broker order. Keep final approval with the human.

## Portfolio scope

- Treat the supplied listed securities as the complete analysis sleeve. Express weights relative to that common-currency sleeve.
- Cash, external assets or liabilities, real estate, and household wealth are outside the current mandate. Do not repeatedly request them or block a listed-securities review because they are absent.
- Tax and transaction-cost modeling are outside the current small-portfolio mandate. Do not make them prerequisites unless the user later expands the scope.
- Require validated current holdings plus synchronized price and FX timestamps before calculating quantities. Include explicit FX whenever any current holding or proposed target is foreign, even if the initial portfolio held only KRW securities. A stored policy is optional: when the user has not supplied one, `rebalance-consult` may create a clearly disclosed, per-run `agent_assumption` policy.
- ETF look-through is required only when an ETF is held or proposed and its underlying concentration materially affects the review.

## Choose the smallest mode

- Pure explanation or cadence question: Answer as portfolio-oversight guidance without resolving a ticker, fetching the portfolio, or creating a schedule. A request expressing current intent, such as `I want monthly rebalancing for my portfolio`, is still a one-time `rebalance-consult`; cadence words do not authorize recurring trades or automation. Route only affirmative, explicit schedule, automatic-run, or reminder intent to safe scheduled oversight. Negated requests and questions about whether or how to automate are guidance, not creation authority.
- `rebalance-consult`: Use automatically when the user asks what to buy or sell, how many shares, how to change the current portfolio, for portfolio recommendations, or to rebalance—even without mode or policy jargon. Run preliminary specialist review, create a versioned CIO policy draft, require the portfolio-risk and red-team roles to accept the exact final draft, then use the deterministic rebalancing validator. Read [references/rebalance-consult.md](references/rebalance-consult.md) before proceeding.
- `daily-monitor`: Perform read-only exception monitoring for freshness failures, price or position anomalies, directly verified issuer/regulatory events, market warnings, and defined policy breaches. Return `NO_ACTION / MONITOR_ONLY` when no trigger fires.
- `monthly-drift`: Reconcile the listed-securities sleeve in a common currency and compare it with stored or user-approved targets or bands. If those inputs are absent, offer `rebalance-consult` with a disclosed per-run policy assumption instead of treating a naïve rebalancing request as a blocked drift check.
- `quarterly-review`: Run the full shared-evidence specialist workflow for listed holdings, relevant ETF look-through, fundamentals, valuation, macro, risk, and red-team review.
- `event-review`: Run a focused review for earnings or guidance, a material filing or regulatory action, a halt, an abnormal gap or drawdown, a policy breach, or a material data-integrity incident.

For long-horizon portfolios, prefer daily exception monitoring, monthly drift review, quarterly full review, and event-driven escalation. Monitoring frequency is not trading frequency. Avoid opening-auction noise as the default decision point; use completed-session or explicitly timestamped snapshots unless the request is specifically an opening-risk check.

## Evidence and action gates

Collect security research evidence (market history, fundamentals, Fed/FRED, and news) once in the main context and share the same sanitized artifacts with subagents. For `rebalance-consult`, use an initial portfolio snapshot only for research context, then refresh and normalize holdings, current prices, and FX once immediately before deterministic planning. Record timestamps and source failures. Keep private account payloads under ignored `data/advisory-runs/` paths and never quote a full payload.

- Missing or failed data changes confidence and claim scope, never bullish or bearish direction.
- Treat `scripts/advisor.py` output as `research_only`; its `NO_TRADE` gate and null sizing cannot be converted mechanically into an action.
- A separate `scripts/rebalance.py` result may be presented only as a non-executable `ADVISORY_SCENARIO` after specialist review and deterministic validation. Do not rewrite or bypass `RECOMMENDATION_NOT_GENERATED`.
- Verify actual issuer/instrument identity upstream and disclose its source and timestamp. For positive additions, pass the typed evidence through the calculator's separate `--instrument-identities-json` input, never inside the policy or its approval. The calculator validates ticker syntax and key consistency, not provider authentication or real-world identity.
- Use `portfolio_risk_quant` and `red_team_quant` in Stage 1 for current-exposure context and research-conclusion challenge, respectively. After the CIO creates the policy, send its exact allocation-semantic revision—targets, bands, caps, quantity steps, exclusions, and tolerances—to both again for Stage 2. Both must return `ACCEPT`; any change to those semantics invalidates prior reviews and repeats Stage 2. Late-bind only `decisionAsOf` from the final planning refresh. `BLOCK` or data-quality `FAIL` returns `RECOMMENDATION_NOT_GENERATED` without calling the calculator.
- Keep every deterministic news item monitor-only with zero directional weight until ingestion provides authenticated provenance. URL hosts, registry labels, and caller booleans are not proof; social and messaging sources are attention, manipulation, crowding, or liquidity-risk sensors only.
- Do not count cross-posts or syndicated copies as independent confirmation.
- Exclude observations after the decision time. Require the repository's portfolio retrieval, decision-age, and FX synchronization bounds; missing timestamps block point-in-time claims.
- In monitoring modes, escalate to the full specialist/CIO workflow only after a trigger or explicit full-review request; `rebalance-consult` itself invokes the specialist workflow. A data-quality `FAIL` keeps the research packet at `NO_TRADE` and makes the quantity result `RECOMMENDATION_NOT_GENERATED`.
- Until a deterministic trigger/state comparator, previous-snapshot state, exchange calendars, and duplicate-alert suppression exist, a scheduled run may only return `NO_ACTION / MONITOR_ONLY` or report a directly verified predefined exception such as an official material event or data-integrity failure; it must not infer a breach or launch a full rebalance from free-form judgment.

## Output

State the mode, listed-securities weight basis, evidence as-of times, source failures, breached triggers, opposing evidence, `policy_source`, `policy_approval_status`, `policy_constraints` with provenance, `engine_safety_limits`, user-facing `policy_review_status` and `reviewers`, upstream identity provenance and limitations, `planning_snapshot`, and escalation status. Review status is an orchestration disclosure, not a cryptographic or deterministic-engine attestation. If the user asks for only the answer, lead with a compact validated BUY/SELL/HOLD adjustment table and put the minimum required assumptions and safety disclosure below it. If no monitoring trigger fires, say `NO_ACTION / MONITOR_ONLY`. For a failed rebalance calculation, say that quantities were not generated and report `RECOMMENDATION_NOT_GENERATED`; never render missing quantities as zero shares. Any portfolio scenario must be non-executable and preserve `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, and `non_executable=true`.

When the user explicitly asks to schedule this skill, put `$stocksnet-portfolio-oversight` in the scheduled prompt, test the same prompt manually first, use narrow read-only access, and notify only on exceptions instead of generating a fresh rebalance narrative every run. Never imply that a recurring task exists unless the app scheduler was actually called successfully.
