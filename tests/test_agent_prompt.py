from stocksnet.agent_prompt import build_codex_prompt, infer_ticker, requests_parallel_agents


def test_infer_ticker_from_korean_company_name():
    assert infer_ticker("인텔 투자 의견 제시") == "INTC.US"


def test_build_codex_prompt_defaults_to_serial_roles_and_commands():
    prompt = build_codex_prompt("인텔 투자 의견 제시")

    assert "INTC.US" in prompt
    assert "data_quality_quant" in prompt
    assert "portfolio_cio_quant" in prompt
    assert "scripts/advisor.py analyze INTC.US" in prompt
    assert "--fetch-news-sources stocktwits reddit gdelt sec rss" in prompt
    assert "subagent 도구를 호출하지 않는다" in prompt


def test_build_codex_prompt_allows_subagents_when_explicitly_requested():
    prompt = build_codex_prompt("인텔 투자 의견을 병렬 에이전트 토론으로 제시")

    assert requests_parallel_agents("인텔 투자 의견을 병렬 에이전트 토론으로 제시")
    assert "Codex subagent 도구를 사용할 수 있다" in prompt
    assert "중복 호출하지 않게 한다" in prompt
