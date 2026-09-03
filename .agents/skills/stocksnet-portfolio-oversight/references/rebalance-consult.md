# Rebalance Consultation

Read this reference only for `rebalance-consult`.

## Intent and defaults

Route an ordinary request such as `포트폴리오 리밸런싱하고 뭘 몇 주 사고팔지 알려줘`, `내 보유 종목을 조정해줘`, or `rebalance my portfolio` here without asking the user to know a mode name, schema, or command.

A cadence-bearing preference such as `I want monthly rebalancing for my portfolio` invokes one current consultation; it does not create recurring autonomous trades or an automation. Only an affirmative, explicit schedule, automatic-run, or reminder request enters the app's safe scheduled-oversight path. Negation and advice/explanation questions are not creation authority, and no recurring task exists unless the scheduler actually succeeds.

Honor user-supplied investment horizon, risk preference, targets, exclusions, and caps. When no stored or explicitly approved allocation policy exists, continue the consultation with a per-run policy whose `source` is `agent_assumption`. Use these disclosed project assumptions unless the user says otherwise:

- long horizon (normally five years or more)
- medium risk
- diversification before further concentration
- the supplied listed securities are the complete 100% analysis sleeve
- self-financing adjustments; purchases must be funded by modeled sales inside the sleeve
- KRW base currency, with synchronized FX whenever a current holding or proposed target is foreign
- cash, external assets and liabilities, taxes, and transaction costs are outside scope

The CIO must disclose every numeric target, band, and concentration cap it selects. An `agent_assumption` is valid for this consultation only and must never be described as user-approved or saved as a durable preference without an explicit request.

The typed policy requires `schemaVersion="1.0"`, `source`, timezone-aware `decisionAsOf`, `baseCurrency="KRW"`, explicit `selfFinancing=true`, complete `targets` rows with `ticker` and `targetWeight` plus optional `minWeight`, `maxWeight`, and positive decimal-string `quantityStep`, and a `constraints` object with required decimal-string `maxResidualWeight` and `maxTargetDeviationWeight` plus optional `singlePositionMaxWeight` and `maxReferencePriceAgeSeconds`. Target weights must sum to one and every current holding must be explicit. `quantityStep` defaults to `"1"`; when supplied it must satisfy the engine's disclosed precision, scale, exponent, and `0.000001`–`1000000` bounds. Use a smaller step only when it is supported and evidenced. An explicit zero target may use an exact fractional exit.

## Workflow

1. Retrieve an initial portfolio snapshot for research context when the local integration is available. Store private run artifacts only under ignored owner-only paths (`umask 077` before shell redirection). Do not treat this initial snapshot as the final planning snapshot, ask the user to run project commands, or hide missing credentials and hard data failures.
2. If the user asks for new securities rather than only redistribution, run the local discovery workflow. Collect price history, fundamentals, macro, and news research evidence once for holdings and viable candidates, then share the same sanitized evidence with every specialist agent; do not let roles refetch it. Verify real instrument identity upstream—especially for proposed additions—and retain separate sourced evidence; a caller label or `verified=true` assertion is not proof. The separate identity JSON uses `schemaVersion="1.0"` and `instrumentIdentities` rows containing only `canonicalTicker`, `nativeSymbol`, `marketCountry`, optional `exchange`, `securityType`, `sourceKind`, `provider`, `evidenceReference`, `observedAt`, and `retrievedAt`. `sourceKind` is one of `broker_instrument_master`, `exchange_reference`, `market_data_provider`, or `operator_observed_broker_instrument`. Unknown fields fail closed; do not include self-attestation such as `status`, `verified`, `verifiedAt`, `authenticated`, `isVerified`, or `verificationStatus`.
3. Run the preliminary data-quality, macro, technical, fundamental, and news/event reviews. In this same Stage 1, have `portfolio_risk_quant` review current exposure/context and `red_team_quant` challenge the research conclusions before any target policy exists. Treat deterministic `scripts/advisor.py` packets as research-only; their `NO_TRADE` and null sizing remain unchanged.
4. Have the CIO produce a complete versioned typed policy draft. Use `source=user_approved` only for a policy the user explicitly supplied or approved; otherwise use `source=agent_assumption` and the defaults above. Every current holding must appear, including an explicit zero target for a full removal.
5. Give the exact same allocation-semantic draft revision to `portfolio_risk_quant` and `red_team_quant`. Revision identity covers targets, bands, caps, quantity steps, exclusions, and required tolerances; `decisionAsOf` is late-bound planning metadata. Each returns `ACCEPT`, `REVISE`, or `BLOCK`. Both must `ACCEPT` the same revision. Any change to those semantics requires a new CIO revision and a fresh review by both; prior accepts do not carry forward. A stored or user-approved policy also goes through this stage, and a CIO-modified semantic revision becomes `agent_assumption` unless the user approves it. `BLOCK` or hard data-quality `FAIL` returns `RECOMMENDATION_NOT_GENERATED` without running the calculator.
6. Record `policy_review_status=ACCEPTED` and both reviewer names for the user only after that loop passes. This is an orchestration disclosure, not cryptographic verification or an engine attestation; do not inject unverifiable review fields into policy or deterministic-engine JSON.
7. Review can outlive the normalizer's decision-age window. Without refetching research, refresh and re-normalize holdings, current prices, and FX once immediately before calculation. Explicitly include FX whenever any current holding or proposed target is foreign, even if the initial holdings snapshot was KRW-only. Late-bind `decisionAsOf` from this refresh and update the planning snapshot; this timestamp does not reopen the accepted allocation-semantic revision. Any other policy-field/value change requires a new revision and both Stage 2 reviews.
8. Save the accepted typed policy under the ignored run-artifact directory and run the deterministic calculator:

   ```bash
   uv run python scripts/rebalance.py plan \
     --portfolio-json NORMALIZED.json \
     --policy-json POLICY.json \
     --output SCENARIO.json
   ```

   Add optional `--reference-prices-json PRICES.json` when the normalized portfolio does not contain every synchronized price needed for current holdings and proposed additions.
   Add `--instrument-identities-json IDENTITIES.json` for every positive proposed addition. This remains separate from policy approval; accepted structure and a nonempty provider are not proof that the provider or issuer was authenticated.

9. Present the engine's positive or negative quantity-step-aligned adjustments only when the result status is `ADVISORY_SCENARIO` or `NO_ACTION`. Preserve decimal-string quantities, residuals, and the rounding summary without coercing them through binary floats. If the user asks for terse instructions, put the compact BUY/SELL/HOLD adjustment table first and keep required assumptions and warnings brief. Label rows as adjustments, never broker orders, and do not add limit prices, time-in-force, or broker payloads.

## Gates and degraded evidence

The deterministic engine validates portfolio structure, ticker syntax, key consistency across portfolio/policy/reference prices and supplied typed identity evidence, quantities and quantity steps, target sum and limits, decision-relative price and FX freshness, portfolio synchronization, price/FX conversion, no oversell, self-financing, rounding, and residual bounds. It does not authenticate a real-world issuer or listing. Perform and disclose that identity verification upstream, including source and timestamp, while treating caller booleans and labels as untrusted. Planning NAV and weights use quantity times base-currency reference price; broker-normalized values remain separate observed fields.

- If validation returns `RECOMMENDATION_NOT_GENERATED`, state `수량 미산출` / `quantities not generated`, name the blockers, and leave deltas null or absent. Never replace blocked or missing deltas with zero.
- Use zero only for a genuine unchanged row produced by a successful calculation; label it `HOLD`.
- A supplemental news-source 429 or sparse social coverage lowers confidence but does not by itself stop the calculation.
- If material ETF look-through is unavailable, freeze or avoid increasing the affected ETF and overlapping exposure, disclose the limitation, and continue when the remaining constraints are verifiable. Block only when a required portfolio constraint cannot be validated.
- Do not infer missing holdings or silently liquidate an omitted position.

Every result is advice for human review, not authority to trade. Preserve the engine's `status`, `recommendation_generated`, `policy_source`, `policy_approval_status`, validated `policy_constraints` and its per-field provenance, `engine_safety_limits`, `planning_snapshot`, `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, and `non_executable=true`. `policy_constraints` contains only `single_position_max_weight`, `max_residual_weight`, `max_target_deviation_weight`, `max_reference_price_age_seconds`, and nested per-field `provenance`; fixed FX and identity freshness limits belong to `engine_safety_limits`. Preserve the summary's `residual_weight_limit` and `target_deviation_weight_limit`. Separately disclose user-facing `policy_review_status`, `reviewers`, upstream identity sources/timestamps and limitations, evidence timestamps, opposing evidence, and material limitations.
