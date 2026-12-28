from stocksnet import agent_prompt
from stocksnet.agent_prompt import (
    build_codex_prompt,
    infer_ticker,
    is_discovery_request,
    is_portfolio_oversight_request,
    is_portfolio_schedule_request,
    is_rebalance_request,
    resolve_ticker,
)


def test_generated_prompts_are_portable_across_checkouts():
    for request in (
        "인텔 투자 의견 제시",
        "AI 반도체 종목을 추천해주세요",
        "내 포트폴리오 검토해줘",
        "포트폴리오 리밸런싱하고 뭘 몇 주 사고팔지 알려줘",
        "리밸런싱이 무엇인지 설명해 주세요",
        "매월 포트폴리오 자동점검 설정해줘",
    ):
        prompt = build_codex_prompt(request, resolution=resolve_ticker(request, online=False))
        assert "stocksnet 저장소" in prompt, request
        assert "/Users/" not in prompt and "/home/" not in prompt, request


def test_infer_ticker_from_korean_company_name():
    assert infer_ticker("인텔 투자 의견 제시") == "INTC.US"


def test_resolve_ticker_uses_dynamic_yahoo_search(monkeypatch):
    def fake_search(query: str, max_results: int = 8):
        assert query == "Palantir"
        assert max_results == 8
        return [
            {
                "symbol": "PLTR",
                "exchange": "NMS",
                "quoteType": "EQUITY",
                "longname": "Palantir Technologies Inc.",
                "score": 21929,
            }
        ]

    monkeypatch.setattr(agent_prompt, "yahoo_search_quotes", fake_search)

    resolution = resolve_ticker("Palantir 투자 의견 제시")

    assert resolution.ticker == "PLTR.US"
    assert resolution.method == "yahoo_search"
    assert resolution.confidence == "high"
    assert resolution.candidates[0].name == "Palantir Technologies Inc."


def test_infer_ticker_uses_dynamic_resolution(monkeypatch):
    monkeypatch.setattr(
        agent_prompt,
        "yahoo_search_quotes",
        lambda query, max_results=8: [{"symbol": "PLTR", "exchange": "NMS", "quoteType": "EQUITY"}],
    )

    assert infer_ticker("Palantir 투자 의견") == "PLTR.US"


def test_theme_discovery_request_is_not_resolved_as_ai_ticker():
    resolution = resolve_ticker(
        "지금 당장 투자할만한 AI / 반도체 / 인프라 종목을 추천해주세요",
        online=False,
    )

    assert resolution.ticker is None
    assert resolution.method == "discovery_request"


def test_build_codex_prompt_routes_theme_discovery_to_discover_workflow():
    prompt = build_codex_prompt("지금 당장 투자할만한 AI / 반도체 / 인프라 종목을 추천해주세요")

    assert "단일 티커 분석이 아니다" in prompt
    assert "scripts/news_sources.py discover" in prompt
    assert "--request" in prompt
    assert "data/advisory-runs/" in prompt
    assert "scripts/advisor.py analyze AI.US" not in prompt


def test_naive_korean_rebalance_request_routes_without_mode_jargon():
    request = "포트폴리오 리밸런싱하고 뭘 몇 주 사고팔지 알려줘"

    assert is_rebalance_request(request) is True
    assert resolve_ticker(request).method == "portfolio_rebalance_request"
    prompt = build_codex_prompt(request)

    assert "$stocksnet-portfolio-oversight" in prompt
    assert "`rebalance-consult`" in prompt
    assert "scripts/rebalance.py plan" in prompt
    assert "source=agent_assumption" in prompt
    assert "ADVISORY_SCENARIO" in prompt
    assert "RECOMMENDATION_NOT_GENERATED" in prompt
    assert "policy_approval_status" in prompt
    assert "policy_constraints" in prompt
    assert "BUY/SELL/HOLD 조정표를 먼저" in prompt
    assert "수량 미산출" in prompt
    assert "null/누락 수량을 0주로 바꾸지 않는다" in prompt
    assert "execution_authorized=false" in prompt
    assert "orders_submitted=false" in prompt
    assert "requires_human_approval=true" in prompt
    assert "non_executable=true" in prompt
    assert "umask 077" in prompt
    assert "<RESOLVE_TICKER>" not in prompt


def test_original_plain_language_request_routes_without_policy_block():
    request = (
        "포트폴리오 리밸런싱을 위한 종목 추천을 부탁드립니다. "
        "판매해야 할 수량과 어떤 종목을 얼마나 구매해야 할 지 지시만 내려주세요. "
        "세금이나 거래금액 등에 대한 고려는 워낙 소액이라 필요 없습니다."
    )

    resolution = resolve_ticker(request, online=False)
    prompt = build_codex_prompt(request)

    assert resolution.method == "portfolio_rebalance_request"
    assert "`rebalance-consult`" in prompt
    assert "source=agent_assumption" in prompt
    assert "POLICY_INPUT_REQUIRED" not in prompt
    assert "scripts/rebalance.py plan" in prompt


def test_colloquial_korean_portfolio_cleanup_routes_to_rebalance():
    request = "내 주식 포트폴리오 좀 정리해줘. 뭘 팔고 몇 주 살까?"

    assert is_rebalance_request(request) is True
    prompt = build_codex_prompt(request)

    assert "`rebalance-consult`" in prompt
    assert "source=agent_assumption" in prompt
    assert "scripts/rebalance.py plan" in prompt


def test_single_name_quantity_question_uses_portfolio_feasibility_route():
    request = "엔비디아 몇 주 살까요?"

    assert is_rebalance_request(request) is True
    prompt = build_codex_prompt(request)

    assert "`rebalance-consult`" in prompt
    assert "전체 상장증권 슬리브" in prompt


def test_common_quantity_phrasings_use_portfolio_feasibility_route():
    for request in (
        "엔비디아 몇 주 사는 게 좋을까?",
        "엔비디아 몇 주 사면 될까?",
        "How many Nvidia shares should I sell?",
    ):
        assert is_rebalance_request(request) is True, request
        assert "무엇을 얼마나 조정할지 인간 승인용" in build_codex_prompt(request)


def test_naive_english_rebalance_request_routes_to_consultation():
    request = "What should I buy and sell in my portfolio, and how many shares?"

    assert is_rebalance_request(request) is True
    prompt = build_codex_prompt(request, parallel_subagents=False)

    assert "`rebalance-consult`" in prompt
    assert "역할들을 직렬 시뮬레이션" in prompt
    assert "scripts/rebalance.py plan" in prompt
    assert "broker order payload" in prompt


def test_plain_single_security_research_does_not_route_to_rebalance():
    assert is_rebalance_request("인텔 투자 의견 제시") is False
    assert is_rebalance_request("인텔 보유 중인데?") is False

    prompt = build_codex_prompt("인텔 투자 의견 제시")

    assert "INTC.US" in prompt
    assert "INTC.US에 대한 read-only 투자 의견" in prompt
    assert "무엇을 얼마나 조정할지 인간 승인용" not in prompt


def test_cadence_questions_route_to_oversight_without_private_data_fetch():
    for request in (
        "포트폴리오 리밸런싱은 얼마나 자주 해야 하나요?",
        "Recommend a monthly rebalancing cadence for my portfolio",
        "How often should I review my portfolio?",
    ):
        assert is_rebalance_request(request) is False, request
        assert is_portfolio_oversight_request(request) is True, request
        assert resolve_ticker(request).method == "portfolio_oversight_request"
        prompt = build_codex_prompt(request)
        assert "$stocksnet-portfolio-oversight" in prompt
        assert "개념이나 적절한 점검 주기" in prompt
        assert "<RESOLVE_TICKER>" not in prompt
        assert "--fetch-portfolio" not in prompt
        assert "toss_invest.py" not in prompt


def test_rebalance_commands_stay_actionable_even_with_cadence_words():
    for request in (
        "Rebalance my portfolio monthly",
        "분기 실적 발표 후 포트폴리오를 리밸런싱해줘",
    ):
        assert is_rebalance_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "`rebalance-consult`" in prompt
        assert "toss_invest.py" in prompt


def test_cadence_bearing_rebalance_intent_is_one_current_scenario_only():
    for request in (
        "I want monthly rebalancing for my portfolio",
        "I would like monthly rebalancing for my portfolio",
        "Please set up monthly rebalancing for my portfolio",
        "매월 포트폴리오 리밸런싱을 원해요",
        "매월 포트폴리오 리밸런싱 부탁해요",
        "Monthly rebalancing for my portfolio",
    ):
        assert is_rebalance_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "`rebalance-consult`" in prompt
        assert "한 번의 현재 자문 시나리오" in prompt
        assert "반복 자동매매나 자동화 생성 권한" in prompt
        assert "개념이나 적절한 점검 주기" not in prompt


def test_naive_portfolio_change_requests_route_to_rebalance_not_discovery():
    for request in (
        "내 포트폴리오를 어떻게 바꾸면 좋을까?",
        "내 포트폴리오를 바꿔줘",
        "포트폴리오 추천해줘",
        "What changes should I make to my portfolio?",
    ):
        assert is_rebalance_request(request) is True, request
        assert is_portfolio_oversight_request(request) is False, request
        resolution = resolve_ticker(request, online=False)
        assert resolution.method == "portfolio_rebalance_request"
        prompt = build_codex_prompt(request)
        assert "`rebalance-consult`" in prompt
        assert "무엇을 얼마나 조정할지 인간 승인용" in prompt


def test_explicit_recurring_request_uses_safe_scheduling_route():
    for request in (
        "Schedule a monthly review of my portfolio",
        "Schedule monthly rebalancing for my portfolio",
        "Run portfolio monitoring automatically every month",
        "Automatically monitor my portfolio monthly",
        "Automatically rebalance my portfolio monthly",
        "Rebalance my portfolio automatically every month",
        "Set up recurring monthly rebalancing for my portfolio",
        "Set up a recurring monthly rebalancing for my portfolio",
        "Please set up an automatic monthly rebalance for my portfolio",
        "Create recurring monthly portfolio reviews",
        "Run an automated monthly review of my portfolio",
        "I would like a recurring monthly portfolio review",
        "Create a monthly reminder to review my portfolio",
        "I want a monthly reminder to review my portfolio",
        "Please create a reminder to review my portfolio monthly",
        "Set up monthly automatic portfolio monitoring",
        "Set up automated monthly portfolio monitoring",
        "Every month, check my portfolio automatically",
        "Remind me monthly to review my portfolio",
        "Set a reminder to review my portfolio monthly",
        "포트폴리오 점검을 매월 자동으로 실행해줘",
        "매월 포트폴리오 자동점검해줘",
        "포트폴리오 월간 자동점검 설정해줘",
    ):
        assert is_portfolio_schedule_request(request) is True, request
        assert is_rebalance_request(request) is False, request
        resolution = resolve_ticker(request, online=False)
        assert resolution.method == "portfolio_schedule_request"
        prompt = build_codex_prompt(request)
        assert "$stocksnet-portfolio-oversight" in prompt
        assert "recurring_task_created=false" in prompt
        assert "prompt generator 자체는 어떤 자동화도 생성하지 않는다" in prompt
        assert "<RESOLVE_TICKER>" not in prompt


def test_schedule_explanation_is_guidance_not_an_automation_request():
    for request in (
        "Explain the schedule for portfolio reviews",
        "Explain how to automatically rebalance my portfolio",
        "Should I automatically rebalance my portfolio monthly?",
        "Should I automatically review my portfolio monthly?",
        "포트폴리오 자동 리밸런싱의 장단점은?",
        "포트폴리오 자동 리밸런싱이 위험한가요?",
        "What are the risks of automatically rebalancing a portfolio?",
        "Can automatic portfolio rebalancing hurt returns?",
        "Why is automatic portfolio rebalancing risky?",
        "Pros and cons of automated portfolio rebalancing",
        "Is automatic portfolio rebalancing safe?",
        "Would automatic rebalancing improve returns?",
        "자동 리밸런싱이 도움이 되나요?",
        "왜 자동 리밸런싱을 하나요?",
        "자동 리밸런싱 해도 될까요?",
        "포트폴리오 자동 점검해도 될까요?",
        "자동 리밸런싱이 좋을까요?",
        "자동 리밸런싱을 추천하나요?",
        "Would you recommend automatic portfolio rebalancing?",
        "Do you recommend automatic portfolio rebalancing?",
        "Could you suggest whether I should automate portfolio reviews?",
        "Do you think I should automate portfolio reviews?",
        "Would you advise me to automate portfolio reviews?",
        "Can you recommend whether we should automate portfolio reviews?",
    ):
        assert is_portfolio_schedule_request(request) is False, request
        assert is_rebalance_request(request) is False, request
        assert is_portfolio_oversight_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "개념이나 적절한 점검 주기" in prompt
        assert "recurring_task_created=false" not in prompt


def test_negated_scheduling_language_is_not_authorization():
    for request in (
        "Do not automatically rebalance my portfolio",
        "Never schedule portfolio reviews",
        "포트폴리오 자동점검하지 마",
        "포트폴리오 월간 알림을 취소해줘",
    ):
        assert is_portfolio_schedule_request(request) is False, request
        assert is_rebalance_request(request) is False, request
        assert is_portfolio_oversight_request(request) is True, request
        assert "명시적 scheduling 요청" not in build_codex_prompt(request)


def test_explicit_single_security_schedules_keep_scheduling_intent():
    for request in (
        "Schedule a monthly review of Nvidia",
        "Remind me monthly to review Nvidia",
        "Automatically review AAPL every month",
        "Schedule a weekly stock review",
    ):
        assert is_portfolio_schedule_request(request) is True, request
        resolution = resolve_ticker(request, online=False)
        assert resolution.method == "portfolio_schedule_request"
        assert "명시적 scheduling 요청" in build_codex_prompt(request)


def test_policy_draft_review_loop_precedes_deterministic_calculation():
    prompt = build_codex_prompt("내 포트폴리오를 어떻게 바꾸면 좋을까?")

    initial_snapshot = prompt.index("연구용 초기 snapshot")
    preliminary = prompt.index("preliminary 단계")
    stage_one_risk = prompt.index("portfolio_risk_quant의 현재 노출/context 검토")
    stage_one_red = prompt.index("red_team_quant의 research-conclusion challenge")
    draft = prompt.index("revision이 식별되는 완전한 typed policy 초안")
    exact_review = prompt.index("동일한 exact allocation-semantic policy draft revision")
    accepted = prompt.index("둘 다 `ACCEPT`한 경우에만")
    final_refresh = prompt.index("한 번의 최종 refresh")
    calculator = prompt.index("uv run python scripts/rebalance.py plan")

    assert initial_snapshot < preliminary
    assert preliminary <= stage_one_risk < draft
    assert preliminary <= stage_one_red < draft
    assert draft < exact_review < accepted < final_refresh < calculator
    assert "substantive numeric change 뒤 이전 ACCEPT를 재사용하지 않는다" in prompt
    assert "user-approved인 정책도 이 stage-2 검토" in prompt
    assert "사용자가 다시 승인하지 않는 한 `source=user_approved`를 유지할 수 없다" in prompt
    assert "`BLOCK` 또는 hard data-quality `FAIL`이면 `RECOMMENDATION_NOT_GENERATED`" in prompt
    assert "policy_review_status=ACCEPTED" in prompt
    assert "암호학적 검증이나 결정론적 엔진 attestation이 아니다" in prompt
    assert "`decisionAsOf`는 이 final planning refresh에서 late-bind" in prompt
    assert "이는 ACCEPT된 allocation-semantic revision을 바꾸지 않는다" in prompt
    assert "다른 policy field/value" in prompt
    assert "두 reviewer의 Stage-2 검토를 다시 받아야 한다" in prompt
    assert "실제 상장 종목 identity를 인증하지 않는다" in prompt
    assert "초기 보유가 KRW-only였더라도 명시적 USD/KRW FX" in prompt
    assert "caller가 붙인 `status`, `verified`, `verifiedAt`, `authenticated`" in prompt
    assert "필수 decimal-string `maxResidualWeight`와 `maxTargetDeviationWeight`" in prompt
    assert "--instrument-identities-json" in prompt
    assert "policy approval의 일부가 아니며" in prompt
    assert "`engine_safety_limits`" in prompt


def test_rebalancing_explanations_use_oversight_without_fetching_holdings():
    for request in (
        "What is portfolio rebalancing?",
        "리밸런싱이 무엇인지 설명해 주세요",
        "리밸런싱이란?",
        "리밸런싱에 대해 알려줘",
        "How to rebalance a portfolio?",
        "Why rebalance a portfolio?",
    ):
        assert is_rebalance_request(request) is False, request
        assert is_portfolio_oversight_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "$stocksnet-portfolio-oversight" in prompt
        assert "포트폴리오, 시세, FX, 뉴스 API를 호출하지 않는다" in prompt
        assert "<RESOLVE_TICKER>" not in prompt


def test_portfolio_trade_action_phrasings_route_to_rebalance():
    for request in (
        "내 포트폴리오에서 엔비디아를 매도해야 할까요?",
        "Sell Nvidia from my portfolio",
        "포트폴리오에서 뭘 사야 하고 뭘 팔아야 할까요?",
        "제 계좌에서 뭘 사고팔아야 할까요?",
        "What should I buy and sell in my holdings?",
    ):
        assert is_rebalance_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "`rebalance-consult`" in prompt
        assert "<RESOLVE_TICKER>" not in prompt


def test_period_and_formatting_language_do_not_trigger_rebalance():
    price_request = "지난 몇 주 사이 엔비디아 주가를 분석해줘"
    company_period_request = "지난 몇 주간 이 회사는 어땠는지 분석해줘"
    performance_request = "내 포트폴리오의 최근 몇 주 수익률을 분석해줘"
    holdings_request = "내 포트폴리오 보유내역을 표로 정리해줘"

    assert is_rebalance_request(price_request) is False
    assert "NVDA.US에 대한 read-only 투자 의견" in build_codex_prompt(price_request)
    assert is_rebalance_request(company_period_request) is False

    for request in (performance_request, holdings_request):
        assert is_rebalance_request(request) is False, request
        assert is_portfolio_oversight_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "현재 포트폴리오의 보유내역, 성과, 상태 또는 모니터링 결과" in prompt
        assert "무엇을 얼마나 조정할지 인간 승인용" not in prompt


def test_market_flow_and_temporal_phrases_do_not_trigger_rebalance():
    research_requests = (
        "지난 몇 주간 엔비디아 매수세를 분석해줘",
        "지난 몇 주 동안 엔비디아를 매수했는데 전망을 알려줘",
    )
    for request in research_requests:
        assert is_rebalance_request(request) is False, request
        assert "read-only 투자 의견" in build_codex_prompt(request)

    portfolio_request = "내 포트폴리오 종목의 최근 매도세를 분석해줘"
    assert is_rebalance_request(portfolio_request) is False
    assert is_portfolio_oversight_request(portfolio_request) is True
    assert "현재 포트폴리오의 보유내역, 성과, 상태 또는 모니터링 결과" in build_codex_prompt(
        portfolio_request
    )


def test_monitoring_and_review_phrasings_use_read_only_oversight():
    for request in (
        "Monitor my portfolio daily",
        "Check my holdings",
        "내 포트폴리오 검토해줘",
        "포트폴리오 리스크를 봐줘",
        "포트폴리오 위험을 봐줘",
        "내 포트폴리오 어때?",
        "포트폴리오 상태 좀 봐줘",
        "보유 종목 보여줘",
    ):
        assert is_rebalance_request(request) is False, request
        assert is_portfolio_oversight_request(request) is True, request
        prompt = build_codex_prompt(request)
        assert "$stocksnet-portfolio-oversight" in prompt
        assert "필요한 포트폴리오 데이터만 read-only로 가져오고" in prompt
        assert "<RESOLVE_TICKER>" not in prompt


def test_theme_buy_question_routes_to_discovery_instead_of_ai_ticker():
    request = "What AI stocks should I buy?"

    assert is_rebalance_request(request) is False
    resolution = resolve_ticker(request, online=False)
    assert resolution.method == "discovery_request"
    assert resolution.ticker is None
    prompt = build_codex_prompt(request)
    assert "scripts/news_sources.py discover" in prompt
    assert "scripts/advisor.py analyze AI.US" not in prompt


def test_general_stock_discovery_phrasings_do_not_require_a_theme():
    for request in (
        "Find promising stocks",
        "Best AI stocks",
        "AI stocks to watch",
        "What stocks should I buy and sell?",
    ):
        assert is_rebalance_request(request) is False, request
        resolution = resolve_ticker(request, online=False)
        assert resolution.method == "discovery_request", request
        assert "scripts/news_sources.py discover" in build_codex_prompt(request)

    company_request = "Recommend Nvidia"
    assert is_discovery_request(company_request) is False
    assert resolve_ticker(company_request, online=False).ticker == "NVDA.US"


def test_single_security_buy_or_sell_questions_stay_in_research_route():
    for request in (
        "Should I buy or sell Nvidia?",
        "Buy or sell Intel?",
        "Is AAPL a buy or sell?",
        "엔비디아를 사야 할까 팔아야 할까?",
        "삼성전자 매수할까요 매도할까요?",
    ):
        assert is_rebalance_request(request) is False, request

    assert resolve_ticker("Should I buy or sell Nvidia?", online=False).ticker == "NVDA.US"
    assert resolve_ticker("Buy or sell Intel?", online=False).ticker == "INTC.US"
    assert resolve_ticker("Is AAPL a buy or sell?", online=False).ticker == "AAPL.US"


def test_english_pronoun_i_is_not_resolved_as_a_ticker():
    resolution = resolve_ticker("I need an investment opinion", online=False)

    assert resolution.ticker is None
    assert resolution.method == "unresolved_offline"


def test_build_codex_prompt_does_not_fail_when_ticker_is_unresolved():
    prompt = build_codex_prompt("상장사가 애매한 회사 투자 의견")

    assert "<RESOLVE_TICKER>" in prompt
    assert "--print-resolution" in prompt


def test_build_codex_prompt_defaults_to_parallel_subagent_debate_and_commands():
    prompt = build_codex_prompt("인텔 투자 의견 제시")

    assert "INTC.US" in prompt
    assert "data_quality_quant" in prompt
    assert "portfolio_cio_quant" in prompt
    assert "scripts/advisor.py analyze INTC.US" in prompt
    assert "data/advisory-runs/" in prompt
    assert "--fetch-news-sources stocktwits reddit telegram gdelt sec rss" in prompt
    assert "기본 모드는 병렬 role review" in prompt
    assert "standing authorization" in prompt
    assert "매번 \"서브에이전트 사용\"이라고 말하지 않아도" in prompt
    assert "독립 컨텍스트로 병렬 실행" in prompt
    assert "중복 호출하지 않게 한다" in prompt
    assert "인간 사용자는 보통 스크립트를 직접 실행하지 않고 자연어로 요청" in prompt
    assert "명령 목록만 사용자에게 넘기는 방식으로 끝내지 않는다" in prompt
    assert "decision_status=research_only" in prompt
    assert "이 단일종목 research 경로의 position delta/max position은 null" in prompt
    assert "별도 `scripts/rebalance.py` validator" in prompt
    assert "이 packet에서 entry 수량을 만들지 않는다" in prompt
    assert "데이터 품질·레드팀·포트폴리오 제약을 방향성 점수로 합산하지 않는다" in prompt


def test_prompt_requires_portfolio_fetch_only_for_portfolio_aware_sizing():
    prompt = build_codex_prompt("내 포트폴리오에서 인텔 비중을 조정할까요?")

    assert "--fetch-portfolio" in prompt
    assert "`rebalance-consult`" in prompt
    assert "scripts/rebalance.py plan" in prompt


def test_discovery_prompt_preserves_no_trade_and_null_sizing():
    prompt = build_codex_prompt("AI 반도체 종목을 발굴해 주세요")

    assert "action은 `no_trade`" in prompt
    assert "position delta와 max position은 null" in prompt
    assert "별도의 `rebalance-consult`" in prompt


def test_generated_shell_commands_quote_the_original_request():
    request = "Find promising stocks; $(touch /tmp/stocksnet-should-not-run)"

    prompt = build_codex_prompt(request)

    assert "--request 'Find promising stocks; $(touch /tmp/stocksnet-should-not-run)'" in prompt
    assert '--request "Find promising stocks; $(touch /tmp/stocksnet-should-not-run)"' not in prompt


def test_build_codex_prompt_can_force_serial_fallback():
    prompt = build_codex_prompt("인텔 투자 의견 제시", parallel_subagents=False)

    assert "직렬 역할 검토 모드" in prompt
    assert "subagent 도구를 호출하지 않는다" in prompt


def test_parallel_agent_language_uses_default_parallel_prompt():
    prompt = build_codex_prompt("인텔 투자 의견을 병렬 에이전트 토론으로 제시")

    assert "기본 모드는 병렬 role review" in prompt
    assert "standing authorization" in prompt
    assert "중복 호출하지 않게 한다" in prompt
