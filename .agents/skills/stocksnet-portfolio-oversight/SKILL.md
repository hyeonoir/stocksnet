---
name: stocksnet-portfolio-oversight
description: Run safe, read-only monitoring and periodic reviews for this repository's listed-securities portfolio. Use for portfolio health checks, drift or rebalancing consultations, event reviews, and scheduled oversight; never use it to place or prepare autonomous orders.
---

# Stocksnet Portfolio Oversight

Operate the current Git repository as a research and risk-oversight system, not an execution engine. Read `AGENTS.md` and the relevant documents under `docs/` before acting. Never place, modify, stage, or cancel an order. Keep final approval with the human.

## Portfolio scope

- Treat the supplied listed securities as the complete analysis sleeve. Express weights relative to that common-currency sleeve.
- Cash, external assets or liabilities, real estate, and household wealth are outside the current mandate. Do not repeatedly request them or block a listed-securities review because they are absent.
- Tax and transaction-cost modeling are outside the current small-portfolio mandate. Do not make them prerequisites unless the user later expands the scope.
- Still require current holdings, an explicit FX rate and timestamp for mixed currencies, and a user-approved benchmark, target ranges, or concentration limits before proposing exact percentage-point changes.
- ETF look-through is required only when an ETF is held or proposed and its underlying concentration materially affects the review.

## Choose the smallest mode

- `daily-monitor`: Perform read-only exception monitoring for freshness failures, price or position anomalies, directly verified issuer/regulatory events, market warnings, and defined policy breaches. Return `NO_ACTION / MONITOR_ONLY` when no trigger fires.
- `monthly-drift`: Reconcile the listed-securities sleeve in a common currency and compare it with user-approved targets or bands. If those policy inputs are absent, return `POLICY_INPUT_REQUIRED`; do not invent them.
- `quarterly-review`: Run the full shared-evidence specialist workflow for listed holdings, relevant ETF look-through, fundamentals, valuation, macro, risk, and red-team review.
- `event-review`: Run a focused review for earnings or guidance, a material filing or regulatory action, a halt, an abnormal gap or drawdown, a policy breach, or a material data-integrity incident.

For long-horizon portfolios, prefer daily exception monitoring, monthly drift review, quarterly full review, and event-driven escalation. Monitoring frequency is not trading frequency. Avoid opening-auction noise as the default decision point; use completed-session or explicitly timestamped snapshots unless the request is specifically an opening-risk check.

## Evidence and action gates

Collect portfolio, market, Fed/FRED, and news evidence once in the main context and share the same sanitized artifacts with subagents. Record timestamps and source failures. Keep private account payloads under ignored `data/advisory-runs/` paths and never quote a full payload.

- Missing or failed data changes confidence and claim scope, never bullish or bearish direction.
- Treat `scripts/advisor.py` output as `research_only`; its `NO_TRADE` gate and null sizing cannot be converted mechanically into an action.
- Keep every deterministic news item monitor-only with zero directional weight until ingestion provides authenticated provenance. URL hosts, registry labels, and caller booleans are not proof; social and messaging sources are attention, manipulation, crowding, or liquidity-risk sensors only.
- Do not count cross-posts or syndicated copies as independent confirmation.
- Exclude observations after the decision time. Require the repository's portfolio retrieval, decision-age, and FX synchronization bounds; missing timestamps block point-in-time claims.
- Escalate to the full specialist/CIO workflow only after a trigger or explicit full-review request. A data-quality `FAIL` remains a no-trade condition.
- Until a typed listed-securities policy, deterministic trigger/feasibility engine, previous-snapshot state, exchange calendars, and duplicate-alert suppression exist, a scheduled run may only return `NO_ACTION / MONITOR_ONLY` or report a directly verified predefined exception such as an official material event or data-integrity failure; it must not infer a breach or launch a full rebalance from free-form judgment.

## Output

State the mode, listed-securities weight basis, evidence as-of times, source failures, breached triggers, opposing evidence, missing policy inputs, and escalation status. If no trigger fires, say `NO_ACTION / MONITOR_ONLY`. If blocked, say `NO_TRADE` and name the gate. Any portfolio scenario must be non-executable and include `requires_human_approval=true`.

When the user explicitly asks to schedule this skill, put `$stocksnet-portfolio-oversight` in the scheduled prompt, test the same prompt manually first, use narrow read-only access, and notify only on exceptions instead of generating a fresh rebalance narrative every run.
