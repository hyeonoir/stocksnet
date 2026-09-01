from stocksnet import agent_prompt
from stocksnet.agent_prompt import build_codex_prompt, infer_ticker, resolve_ticker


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
    assert "typed investment-policy/feasibility validator가 없으므로" in prompt
    assert "검증된 상장증권 슬리브·사용자 승인 목표/밴드·feasibility 입력" in prompt
    assert "실행형 action, max position, entry 수량을 제시하지 않는다" in prompt
    assert "데이터 품질·레드팀·포트폴리오 제약을 방향성 점수로 합산하지 않는다" in prompt


def test_prompt_requires_portfolio_fetch_only_for_portfolio_aware_sizing():
    prompt = build_codex_prompt("내 포트폴리오에서 인텔 비중을 조정할까요?")

    assert "--fetch-portfolio" in prompt
    assert "일반 기업 리서치 요청에는" in prompt


def test_discovery_prompt_preserves_no_trade_and_null_sizing():
    prompt = build_codex_prompt("AI 반도체 종목을 발굴해 주세요")

    assert "action은 `no_trade`" in prompt
    assert "position delta와 max position은 null" in prompt


def test_build_codex_prompt_can_force_serial_fallback():
    prompt = build_codex_prompt("인텔 투자 의견 제시", parallel_subagents=False)

    assert "직렬 역할 검토 모드" in prompt
    assert "subagent 도구를 호출하지 않는다" in prompt


def test_parallel_agent_language_uses_default_parallel_prompt():
    prompt = build_codex_prompt("인텔 투자 의견을 병렬 에이전트 토론으로 제시")

    assert "기본 모드는 병렬 role review" in prompt
    assert "standing authorization" in prompt
    assert "중복 호출하지 않게 한다" in prompt
