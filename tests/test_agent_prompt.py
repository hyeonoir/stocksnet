from stocksnet.agent_prompt import build_codex_prompt, infer_ticker


def test_infer_ticker_from_korean_company_name():
    assert infer_ticker("인텔 투자 의견 제시") == "INTC.US"


def test_build_codex_prompt_includes_subagents_and_commands():
    prompt = build_codex_prompt("인텔 투자 의견 제시")

    assert "INTC.US" in prompt
    assert "data_quality_quant" in prompt
    assert "portfolio_cio_quant" in prompt
    assert "scripts/advisor.py analyze INTC.US" in prompt
    assert "--fetch-news-sources stocktwits reddit gdelt sec rss" in prompt
