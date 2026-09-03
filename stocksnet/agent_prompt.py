"""Prompt helpers for natural-language advisory requests."""

from __future__ import annotations

from dataclasses import dataclass
import re
import shlex


TICKER_HINTS = {
    "intel": "INTC.US",
    "인텔": "INTC.US",
    "nvidia": "NVDA.US",
    "엔비디아": "NVDA.US",
    "apple": "AAPL.US",
    "애플": "AAPL.US",
    "microsoft": "MSFT.US",
    "마이크로소프트": "MSFT.US",
    "tesla": "TSLA.US",
    "테슬라": "TSLA.US",
    "amd": "AMD.US",
    "broadcom": "AVGO.US",
    "브로드컴": "AVGO.US",
}


US_YAHOO_EXCHANGES = {"ASE", "BATS", "NCM", "NGM", "NMS", "NYQ", "PCX"}
YAHOO_SUFFIX_TO_EODHD = {
    "AS": "AS",
    "BR": "BR",
    "DE": "F",
    "F": "F",
    "HK": "HK",
    "KQ": "KQ",
    "KS": "KO",
    "L": "LSE",
    "PA": "PA",
    "SS": "SHG",
    "SW": "SW",
    "SZ": "SHE",
    "T": "TSE",
    "TO": "TO",
    "V": "V",
}
REQUEST_WORD_PATTERN = re.compile(
    r"투자|의견|제시|해주세요|해줘|분석|종목|매수|매도|보유|전망|리뷰|"
    r"investment|view|opinion|stock|ticker|buy|sell|hold|analyze|analysis|on|for",
    re.IGNORECASE,
)
DISCOVERY_WORD_PATTERN = re.compile(
    r"추천|찾|발굴|후보|스크리닝|유망|종목들|promising|best|top|recommend|discover|find|screen|"
    r"candidates|queue|watch(?:list)?",
    re.IGNORECASE,
)
DISCOVERY_BUY_PATTERN = re.compile(
    r"\b(?:what|which)\b.{0,50}\b(?:stocks?|etfs?)\b.{0,40}\b(?:buy|consider|own)\b|"
    r"(?:어떤|무슨).{0,30}종목.{0,30}(?:사야|살까|매수|고를)",
    re.IGNORECASE,
)
THEME_WORD_PATTERN = re.compile(
    r"\bAI\b|artificial intelligence|semiconductor|chip|infrastructure|"
    r"인공지능|반도체|칩|인프라|데이터센터",
    re.IGNORECASE,
)
STRONG_DISCOVERY_PATTERN = re.compile(
    r"(?:추천|찾아|찾|발굴|유망).{0,30}(?:종목|주식)|"
    r"(?:종목|주식).{0,30}(?:추천|찾아|발굴|후보)|"
    r"\b(?:find|discover|recommend|screen)\b.{0,40}\b(?:promising\s+)?(?:stocks?|equities|etfs?)\b|"
    r"\b(?:best|top|promising)\b.{0,24}\b(?:stocks?|equities|etfs?)\b|"
    r"\b(?:stocks?|equities|etfs?)\b.{0,24}\b(?:to\s+watch|watchlist)\b",
    re.IGNORECASE,
)
EXPLICIT_REBALANCE_PATTERN = re.compile(r"리밸런싱|리밸런스|rebalance|rebalancing", re.IGNORECASE)
REBALANCE_COMMAND_PATTERN = re.compile(
    r"리밸런싱(?:을\s*)?(?:해\s*줘|해주세요|해줘|하자|하고\b|해서\b|진행해|실행해|시켜)|"
    r"^\s*(?:please\s+)?rebalance\b|\b(?:can|could|would|will)\s+you\s+rebalance\b",
    re.IGNORECASE,
)
REBALANCE_INTENT_PATTERN = re.compile(
    r"리밸런싱(?:을\s*)?(?:원해요|원해|원합니다|하고\s*싶어요|하고\s*싶다|부탁해요|부탁드립니다)|"
    r"\b(?:i\s+)?(?:want|would\s+like)\b.{0,36}\brebalancing\b.{0,24}\bfor\s+my\s+portfolio\b|"
    r"\bplease\s+set\s+up.{0,30}\brebalancing\b.{0,20}\bfor\s+my\s+portfolio\b",
    re.IGNORECASE,
)
PORTFOLIO_SCHEDULE_PATTERN = re.compile(
    r"^\s*(?:please\s+)?(?:schedule|automate)\b|"
    r"\b(?:can|could|would)\s+you\s+(?:please\s+)?(?:schedule|automate)\b|"
    r"\b(?:can|could|would)\s+you\s+(?:please\s+)?automatically\b.{0,40}\b(?:run|monitor|check|review|rebalance)\b|"
    r"\b(?:i\s+)?(?:want|would\s+like)\s+to\s+schedule\b|"
    r"\b(?:create|add|set\s+up)\b.{0,40}\b(?:a\s+)?reminder\b|"
    r"\b(?:i\s+)?(?:want|would\s+like)\b.{0,32}\b(?:a\s+)?reminder\b|"
    r"\b(?:run|monitor|check|review|rebalance)\b.{0,40}\bautomatically\b|"
    r"\bautomatically\b.{0,40}\b(?:run|monitor|check|review|rebalance)\b|"
    r"\b(?:create|set\s+up|enable|start)\b.{0,32}\brecurring\b|"
    r"\b(?:i\s+)?(?:want|would\s+like)\b.{0,32}\brecurring\b|"
    r"\b(?:run|monitor|check|review|rebalance)\b.{0,32}\b(?:automatic|automated)\b|"
    r"\b(?:set\s+up|create|enable|start)\b.{0,40}\b(?:automatic|automated)\b|"
    r"\bremind\s+me\b|\bset\b.{0,16}\b(?:a\s+)?reminder\b|"
    r"(?:예약|스케줄)(?:을\s*)?(?:해|해주세요|해줘|설정|등록)|"
    r"(?<![가-힣])자동(?:으로|화)?(?![가-힣]).{0,20}(?:실행|점검|검토|모니터링|감시|리밸런싱)|"
    r"(?:실행|점검|검토|모니터링|감시|리밸런싱).{0,20}(?<![가-힣])자동으로(?![가-힣])|"
    r"자동\s*(?:점검|검토|모니터링|감시|리밸런싱)(?:을\s*)?\s*(?:해|해주세요|해줘|실행|설정)|"
    r"리마인드(?:해|해주세요|해줘|설정)|알림.{0,12}(?:설정|해|줘)",
    re.IGNORECASE,
)
AFFIRMATIVE_SCHEDULE_COMMAND_PATTERN = re.compile(
    r"^\s*(?:please\s+)?(?:schedule|automate)\b|"
    r"^\s*(?:please\s+)?automatically\b.{0,40}\b(?:run|monitor|check|review|rebalance)\b|"
    r"^\s*(?:please\s+)?(?:run|monitor|check|review|rebalance)\b.{0,40}\bautomatically\b|"
    r"\b(?:can|could|would)\s+you\s+(?:please\s+)?(?:schedule|automate)\b|"
    r"\b(?:can|could|would)\s+you\s+(?:please\s+)?automatically\b.{0,40}\b(?:run|monitor|check|review|rebalance)\b|"
    r"\b(?:i\s+)?(?:want|would\s+like)\s+to\s+schedule\b|"
    r"\b(?:create|add|set\s+up|enable|start)\b.{0,40}\b(?:reminder|recurring|automatic|automated)\b|"
    r"\b(?:i\s+)?(?:want|would\s+like)\b.{0,32}\b(?:reminder|recurring)\b|"
    r"\bremind\s+me\b|\bset\b.{0,16}\b(?:a\s+)?reminder\b|"
    r"(?:예약|스케줄)(?:을\s*)?(?:해|해주세요|해줘|설정|등록)|"
    r"(?:자동|리마인드|알림).{0,24}(?:실행해|설정해|등록해|해주세요|해줘)",
    re.IGNORECASE,
)
SCHEDULE_NEGATION_PATTERN = re.compile(
    r"\b(?:do\s+not|don't|dont|never)\b.{0,64}\b(?:schedule|automatic(?:ally)?|automated|recurring|remind(?:er)?)\b|"
    r"(?:예약|스케줄|자동|리마인드|알림).{0,24}(?:하지\s*마|말아|취소|해제|중지)",
    re.IGNORECASE,
)
SCHEDULE_ADVICE_PATTERN = re.compile(
    r"(?=.*(?:\bautomat(?:e|ed|ic(?:ally)?|ion)\b|\brecurring\b|\brebalanc|"
    r"자동|리밸런싱|리밸런스|스케줄|예약|리마인드|알림))"
    r"(?:^\s*(?:should|can|could|would)\s+(?:i|we)\b|"
    r"^\s*(?:what|why|how)\b|"
    r"^\s*(?:무엇|뭐|왜|어떻게)|"
    r"^\s*(?:would|could|can|should|does|is|are|will)\s+(?!you\b)|"
    r"^\s*(?:do|would|could|can|should)\s+you\b.{0,32}\b(?:recommend|think|advise|suggest)\b|"
    r".*\b(?:is\s+it|would\s+it\s+be)\b.{0,32}\b(?:appropriate|good|wise|better|useful)\b|"
    r".*\b(?:risks?|risky|safe|safety|effective(?:ness)?|pros?\s+and\s+cons?|advantages?|disadvantages?|benefits?|hurt\s+returns?|improve\s+returns?)\b|"
    r".*(?:장단점|위험|안전|부작용|도움|효과|필요성|괜찮|좋은가|좋을까|나쁜가|"
    r"해도\s*(?:될까|되나|돼|괜찮)|추천하(?:나|나요)|권하(?:나|나요)|"
    r"수익.{0,12}(?:영향|해치|악화)))",
    re.IGNORECASE,
)
SECURITY_CONTEXT_PATTERN = re.compile(
    r"\b(?:stocks?|shares?|equities|etfs?|ticker)\b|종목|주식",
    re.IGNORECASE,
)
CADENCE_PATTERN = re.compile(
    r"주기|빈도|얼마나\s*자주|매일|매주|매월|분기|cadence|frequency|how often|daily|weekly|monthly|quarterly",
    re.IGNORECASE,
)
CADENCE_GUIDANCE_PATTERN = re.compile(
    r"주기|빈도|얼마나\s*자주|얼마마다|적절(?:한|할|해)|해야\s*(?:하나|할까|돼|되나)|"
    r"cadence|frequency|how\s+often|how\s+frequently|recommended\s+interval|"
    r"\bshould\b.{0,40}\brebalanc|\brebalanc.{0,40}\bshould\b",
    re.IGNORECASE,
)
EXPLANATION_PATTERN = re.compile(
    r"무엇인지|뭔지|뭐야|이란|뜻|원리|필요성|에\s*대해.{0,16}(?:알려|설명)|"
    r"설명(?:해|해주세요)?|what\s+is|what\s+does|explain|meaning|how\s+(?:do|does|to)|why\s+rebalance",
    re.IGNORECASE,
)
PORTFOLIO_CONTEXT_PATTERN = re.compile(
    r"포트폴리오|보유\s*종목|(?:내|제)\s*계좌|내\s*주식|portfolio|holdings|positions|allocation|my\s+account",
    re.IGNORECASE,
)
KOREAN_BUY_PATTERN = re.compile(
    r"매수(?!\s*(?:세|량|동향|추세|압력|신호))|구매|"
    r"(?<![가-힣])(?:사야|사고|사서|사도|사는|사면|살까|살까요|살지|살래)|추가\s*매입",
    re.IGNORECASE,
)
KOREAN_SELL_PATTERN = re.compile(
    r"매도(?!\s*(?:세|량|동향|추세|압력|신호))|판매|"
    r"(?<![가-힣])(?:팔아|팔고|팔까|팔까요|팔지)|처분(?:해|할|해야)|줄여|줄일",
    re.IGNORECASE,
)
ENGLISH_BUY_PATTERN = re.compile(r"\b(?:buy|purchase|add)\b", re.IGNORECASE)
ENGLISH_SELL_PATTERN = re.compile(r"\b(?:sell|trim|exit|reduce)\b", re.IGNORECASE)
COMBINED_TRADE_PATTERN = re.compile(r"(?<![가-힣])(?:사고\s*팔|팔고\s*사)", re.IGNORECASE)
ALLOCATION_ACTION_PATTERN = re.compile(
    r"비중.{0,12}(?:조정|변경|줄이|늘리|추천|제안)|"
    r"(?:조정|재배분)(?:해|하자|할까|해야|하고|해주세요)|"
    r"어떻게.{0,24}(?:바꾸|변경|조정)|(?:바꿔|바꾸자|변경해|손봐|개선해)(?:줘|주세요)?|"
    r"포트폴리오.{0,16}(?:추천|제안)(?:해|해주세요|해줘)?|"
    r"\b(?:adjust|resize|reallocate)\b.{0,24}\b(?:portfolio|allocation|position|weight)s?\b|"
    r"\bchanges?\b.{0,40}\bportfolio\b",
    re.IGNORECASE,
)
QUANTITY_TRADE_PATTERN = re.compile(
    r"(?:몇\s*주(?!\s*(?:간|동안|사이|전|후|째))|수량(?:을|은|이)?).{0,30}"
    r"(?:매수(?!\s*(?:세|량|동향|추세|압력|신호))|매도(?!\s*(?:세|량|동향|추세|압력|신호))|"
    r"구매|판매|(?<![가-힣])(?:사야|사고|사는|사면|살까|살까요|팔아|팔고|팔까|팔까요))|"
    r"(?:매수(?!\s*(?:세|량|동향|추세|압력|신호))|매도(?!\s*(?:세|량|동향|추세|압력|신호))|"
    r"구매|판매|(?<![가-힣])(?:사야|사고|사는|사면|살까|살까요|팔아|팔고|팔까|팔까요)).{0,30}"
    r"(?:몇\s*주(?!\s*(?:간|동안|사이|전|후|째))|수량)|"
    r"how\s+many.{0,30}\bshares?\b.{0,30}\b(?:buy|sell|purchase|trim)\b|"
    r"\b(?:buy|sell|purchase|trim)\b.{0,30}how\s+many.{0,30}\bshares?\b",
    re.IGNORECASE,
)
OVERSIGHT_DATA_PATTERN = re.compile(
    r"보유\s*내역|보유\s*현황|수익률|성과|어때|상태.{0,10}(?:봐|알려|어때)|"
    r"(?:보유\s*종목|보유\s*내역).{0,12}(?:보여|알려)|"
    r"(?:검토|점검|확인|모니터링|감시)(?:해|해줘|해주세요|하자)|(?:리스크|위험).{0,12}(?:봐|점검|검토)|"
    r"(?:매수|매도)(?:세|\s*(?:동향|추세|압력|신호)).{0,16}(?:분석|봐|알려)|"
    r"표로\s*정리|^\s*(?:please\s+)?(?:monitor|check|review)\b|"
    r"\b(?:can|could|would)\s+you\s+(?:please\s+)?(?:monitor|check|review)\b|"
    r"\bhow\s+(?:is|are)\b.{0,24}\b(?:portfolio|holdings|positions)\b.{0,20}\b(?:doing|performing)\b|"
    r"portfolio.{0,20}(?:health|performance|status)|show.{0,20}holdings|list.{0,20}positions|"
    r"check.{0,20}holdings",
    re.IGNORECASE,
)
NON_TICKER_UPPERCASE_WORDS = {"AI", "CEO", "CFO", "ETF", "FED", "I", "SEC", "US"}


@dataclass(frozen=True)
class TickerCandidate:
    ticker: str
    symbol: str
    name: str
    exchange: str
    quote_type: str
    score: float
    source: str


@dataclass(frozen=True)
class TickerResolution:
    ticker: str | None
    query: str
    confidence: str
    method: str
    candidates: tuple[TickerCandidate, ...] = ()
    error: str | None = None


def infer_ticker_hint(text: str) -> str | None:
    normalized = text.strip()
    lowered = normalized.lower()
    for alias, ticker in TICKER_HINTS.items():
        if alias in lowered or alias in normalized:
            return ticker
    for match in re.finditer(r"\b([A-Z]{1,5})(?:\.([A-Z]{2,4}))?\b", normalized):
        symbol = match.group(1)
        suffix = match.group(2)
        if suffix is None and symbol in NON_TICKER_UPPERCASE_WORDS:
            continue
        return f"{symbol}.{suffix}" if suffix else f"{symbol}.US"
    return None


def is_discovery_request(text: str) -> bool:
    if PORTFOLIO_CONTEXT_PATTERN.search(text) and ALLOCATION_ACTION_PATTERN.search(text):
        return False
    return bool(
        STRONG_DISCOVERY_PATTERN.search(text)
        or DISCOVERY_BUY_PATTERN.search(text)
        or (
            THEME_WORD_PATTERN.search(text)
            and (DISCOVERY_WORD_PATTERN.search(text) or DISCOVERY_BUY_PATTERN.search(text))
        )
    )


def is_portfolio_schedule_request(text: str) -> bool:
    if not PORTFOLIO_SCHEDULE_PATTERN.search(text):
        return False
    if SCHEDULE_NEGATION_PATTERN.search(text):
        return False
    affirmative_command = AFFIRMATIVE_SCHEDULE_COMMAND_PATTERN.search(text) is not None
    if not affirmative_command and (
        SCHEDULE_ADVICE_PATTERN.search(text)
        or EXPLANATION_PATTERN.search(text)
        or CADENCE_GUIDANCE_PATTERN.search(text)
    ):
        return False
    return bool(
        PORTFOLIO_CONTEXT_PATTERN.search(text)
        or EXPLICIT_REBALANCE_PATTERN.search(text)
        or SECURITY_CONTEXT_PATTERN.search(text)
        or infer_ticker_hint(text)
    )


def is_rebalance_request(text: str) -> bool:
    if is_portfolio_schedule_request(text):
        return False
    if SCHEDULE_NEGATION_PATTERN.search(text):
        return False
    if REBALANCE_COMMAND_PATTERN.search(text):
        return True
    if REBALANCE_INTENT_PATTERN.search(text):
        return True
    if QUANTITY_TRADE_PATTERN.search(text):
        return True
    if COMBINED_TRADE_PATTERN.search(text) and PORTFOLIO_CONTEXT_PATTERN.search(text):
        return True
    has_buy = KOREAN_BUY_PATTERN.search(text) is not None or ENGLISH_BUY_PATTERN.search(text) is not None
    has_sell = KOREAN_SELL_PATTERN.search(text) is not None or ENGLISH_SELL_PATTERN.search(text) is not None
    if PORTFOLIO_CONTEXT_PATTERN.search(text) and (has_buy or has_sell or ALLOCATION_ACTION_PATTERN.search(text)):
        return True
    if SCHEDULE_ADVICE_PATTERN.search(text):
        return False
    if EXPLICIT_REBALANCE_PATTERN.search(text):
        return not (CADENCE_GUIDANCE_PATTERN.search(text) or EXPLANATION_PATTERN.search(text))
    return False


def is_portfolio_oversight_request(text: str) -> bool:
    if is_portfolio_schedule_request(text) or is_rebalance_request(text):
        return False
    has_context = PORTFOLIO_CONTEXT_PATTERN.search(text) or EXPLICIT_REBALANCE_PATTERN.search(text)
    return bool(
        has_context
        and (
            CADENCE_PATTERN.search(text)
            or EXPLANATION_PATTERN.search(text)
            or OVERSIGHT_DATA_PATTERN.search(text)
            or SCHEDULE_NEGATION_PATTERN.search(text)
            or SCHEDULE_ADVICE_PATTERN.search(text)
        )
    )


def infer_ticker(text: str, *, online: bool = True) -> str | None:
    return resolve_ticker(text, online=online).ticker


def ticker_query_from_request(text: str) -> str:
    cleaned = REQUEST_WORD_PATTERN.sub(" ", text)
    cleaned = re.sub(r"[\"'`“”‘’.,:;!?()\[\]{}]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or text.strip()


def normalize_yahoo_symbol(symbol: str, exchange: str = "") -> str:
    if "." not in symbol:
        return f"{symbol}.US" if exchange in US_YAHOO_EXCHANGES else symbol
    base, suffix = symbol.rsplit(".", 1)
    return f"{base}.{YAHOO_SUFFIX_TO_EODHD.get(suffix, suffix)}"


def yahoo_search_quotes(query: str, max_results: int = 8) -> list[dict]:
    import yfinance as yf

    search = yf.Search(query, max_results=max_results)
    return list(search.quotes or [])


def resolve_ticker(text: str, *, online: bool = True) -> TickerResolution:
    query = ticker_query_from_request(text)
    if is_portfolio_schedule_request(text):
        return TickerResolution(ticker=None, query=query, confidence="none", method="portfolio_schedule_request")
    if is_rebalance_request(text):
        return TickerResolution(ticker=None, query=query, confidence="none", method="portfolio_rebalance_request")
    if is_portfolio_oversight_request(text):
        return TickerResolution(ticker=None, query=query, confidence="none", method="portfolio_oversight_request")
    if is_discovery_request(text):
        return TickerResolution(ticker=None, query=query, confidence="none", method="discovery_request")
    explicit = infer_ticker_hint(text)
    if explicit:
        return TickerResolution(
            ticker=explicit,
            query=query,
            confidence="high",
            method="explicit_or_hint",
            candidates=(TickerCandidate(explicit, explicit.split(".", 1)[0], "", "", "EQUITY", 1.0, "local"),),
        )
    if not online:
        return TickerResolution(ticker=None, query=query, confidence="none", method="unresolved_offline")
    try:
        quotes = yahoo_search_quotes(query)
    except Exception as exc:
        return TickerResolution(
            ticker=None,
            query=query,
            confidence="none",
            method="yahoo_search_failed",
            error=f"{type(exc).__name__}: {exc}",
        )
    candidates = []
    for item in quotes:
        quote_type = str(item.get("quoteType") or item.get("typeDisp") or "")
        if quote_type.upper() not in {"EQUITY", "ETF"}:
            continue
        symbol = str(item.get("symbol") or "").strip()
        if not symbol:
            continue
        exchange = str(item.get("exchange") or "")
        candidates.append(
            TickerCandidate(
                ticker=normalize_yahoo_symbol(symbol, exchange),
                symbol=symbol,
                name=str(item.get("longname") or item.get("shortname") or ""),
                exchange=exchange,
                quote_type=quote_type,
                score=float(item.get("score") or 0.0),
                source="yahoo",
            )
        )
    if not candidates:
        return TickerResolution(ticker=None, query=query, confidence="none", method="yahoo_search_empty")
    us_candidates = [candidate for candidate in candidates if candidate.ticker.endswith(".US")]
    selected = us_candidates[0] if us_candidates else candidates[0]
    confidence = "high" if len(candidates) == 1 or selected in us_candidates else "medium"
    return TickerResolution(
        ticker=selected.ticker,
        query=query,
        confidence=confidence,
        method="yahoo_search",
        candidates=tuple(candidates[:5]),
    )


def build_codex_prompt(
    request: str,
    ticker: str | None = None,
    parallel_subagents: bool | None = None,
    resolution: TickerResolution | None = None,
) -> str:
    if is_portfolio_schedule_request(request):
        return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet`의 `$stocksnet-portfolio-oversight`를 사용하는 명시적 scheduling 요청으로 처리한다. 이 경로는 티커 분석이나 현재 리밸런싱 수량 계산이 아니다.

1. `AGENTS.md`와 스킬의 scheduled-oversight 경계를 읽는다. 반복 작업은 read-only monitoring/review만 허용하며 정기 주문, 자동매매, 자동 리밸런싱은 만들지 않는다.
2. 이 prompt generator 자체는 어떤 자동화도 생성하지 않는다. 실제 Codex 앱 scheduler 도구가 현재 컨텍스트에서 제공되고 사용자가 명시적으로 일정을 요청한 경우에만 그 도구로 `$stocksnet-portfolio-oversight` monitoring prompt를 등록한다. raw cron 지시나 우회 스케줄을 만들지 않는다.
3. 예약 실행은 변화가 없을 때 조용히 있고, 확인된 예외·실패·사용자 조치 필요가 있을 때만 알리도록 한다. 주문 권한은 없고 포트폴리오 조정은 인간 승인 후 별도의 1회 `rebalance-consult`에서만 검토한다.
4. 최종 답변은 scheduler 도구의 실제 결과를 근거로 작업이 생성됐는지 명시한다. 도구를 호출하지 않았거나 사용할 수 없으면 `recurring_task_created=false`라고 밝히며 생성됐다고 암시하지 않는다."""

    if is_rebalance_request(request):
        shell_request = shlex.quote(request)
        review_step = (
            "Codex subagent 도구가 사용 가능하면 동일한 evidence를 공유해 역할들을 병렬 실행한다."
            if parallel_subagents is not False
            else "사용자 요청에 따라 subagent를 호출하지 않고 동일한 evidence로 역할들을 직렬 시뮬레이션한다."
        )
        return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet`의 `$stocksnet-portfolio-oversight`를 `rebalance-consult`로 실행해 무엇을 얼마나 조정할지 인간 승인용 비실행 자문 시나리오를 만든다. 사용자가 모드명, 정책 스키마, CLI를 몰라도 요청 의도를 이 경로로 해석한다. 월간·분기 등 cadence가 포함되어도 이번 실행은 한 번의 현재 자문 시나리오일 뿐이며 반복 자동매매나 자동화 생성 권한이 아니다. 브로커 주문은 제출·준비·내보내기·수정·취소하지 않는다.

1. `AGENTS.md`, 스킬의 `SKILL.md`, `references/rebalance-consult.md`, 관련 운영 문서를 읽는다. 사용자의 원문 제약을 우선한다.

2. 로컬 연동으로 현재 포트폴리오의 연구용 초기 snapshot을 가져와 ignored run 디렉터리에 보관하고, 전체 상장증권 슬리브를 공통 통화로 파악한다. 이 초기 snapshot은 specialist context용이며 최종 수량 계산용 snapshot이 아니다. 사용자가 스크립트를 직접 실행하게 하지 않는다:

```bash
umask 077
run_dir="data/advisory-runs/$(date -u +%Y%m%dT%H%M%SZ)-rebalance"
mkdir -p "$run_dir"
uv run python scripts/toss_invest.py --format json portfolio --with-market-data > "$run_dir/portfolio.raw.json"
```

혼합 통화이면 명시적인 FX 값·출처·시각과 decision/portfolio/retrieval/reference-price 시각으로 `scripts/portfolio.py normalize`을 실행한다. 기존 단일종목 evidence를 수집할 때는 `scripts/advisor.py analyze TICKER --fetch-portfolio`를 메인 컨텍스트에서 한 번만 실행한다. 비밀이나 전체 private payload를 답변에 인용하지 않는다.

3. 요청이 신규 종목 추천을 포함하면 shell-safe 원문 `{shell_request}`를 `scripts/news_sources.py discover --sources all --request`에 전달한다. 현재 보유종목과 게이트를 통과한 후보에 대해 가격 이력, fundamentals, EODHD, Fed/FRED, 뉴스 research evidence를 메인 컨텍스트에서 한 번만 수집하고 동일한 sanitized evidence를 모든 specialist와 공유한다. 보조 뉴스 429나 social-only 상태는 confidence/coverage 제한이지 자동 중단이나 방향성 신호가 아니다.

4. {review_step} 이 preliminary 단계에는 data_quality_quant, macro_fed_quant, price_technical_quant, fundamental_valuation_quant, news_event_quant와 함께 portfolio_risk_quant의 현재 노출/context 검토 및 red_team_quant의 research-conclusion challenge를 포함한다. 각 `scripts/advisor.py` 결과의 `research_only`, `action=no_trade`, `NO_TRADE`, null sizing은 그대로 유지하며 매매 수량으로 변환하지 않는다. data_quality_quant 또는 메인 컨텍스트가 모든 현재 종목과 제안 후보의 실제 issuer/instrument identity를 신뢰 가능한 upstream 자료로 확인한다. 특히 positive proposed addition에는 policy와 분리된 typed identity evidence 파일을 만들고 `schemaVersion`, `instrumentIdentities` 각 row에는 허용된 `canonicalTicker`, `nativeSymbol`, `marketCountry`, optional `exchange`, `securityType`, `sourceKind`, `provider`, `evidenceReference`, `observedAt`, `retrievedAt`만 보존한다. 알 수 없는 필드는 실패한다. caller가 붙인 `status`, `verified`, `verifiedAt`, `authenticated`, `isVerified`, `verificationStatus` Boolean/label은 증거가 아니며 입력에 넣지 않는다.

5. preliminary 검토 뒤 portfolio_cio_quant가 revision이 식별되는 완전한 typed policy 초안을 만든다. 저장되거나 명시적으로 승인된 정책이 없더라도 중단하지 말고 `source=agent_assumption`으로 이번 실행에만 다음 기본값을 사용한다: 장기, 중위험, 분산 우선, KRW 기준, self-financing 상장증권 슬리브. 현금·외부자산·부채·세금·거래비용은 범위 밖이다. 초안은 모든 target, 숫자 band/cap, quantity step, 명시적 `selfFinancing=true`, 필수 decimal-string `maxResidualWeight`와 `maxTargetDeviationWeight`를 포함한다. `quantityStep`은 생략 시 `"1"`이고, 제공할 때는 엔진이 공개하는 precision/scale/exponent 및 `0.000001`–`1000000` 범위를 만족하는 decimal string이어야 한다. upstream identity evidence는 정책과 승인 상태에 포함시키지 않고 별도 입력으로 함께 전달한다. 모든 숫자 목표와 한도를 공개하고 이 가정을 사용자 승인 정책이라고 부르거나 저장하지 않는다.

6. portfolio_risk_quant와 red_team_quant가 동일한 exact allocation-semantic policy draft revision을 각각 검토해 `ACCEPT`, `REVISE`, 또는 `BLOCK`을 반환한다. 여기서 revision identity는 target, band, cap, quantity step, exclusion, required tolerance를 모두 포함한다. 둘 다 `ACCEPT`한 경우에만 CIO가 그 revision을 final policy로 고정한다. 어느 reviewer든 숫자 변경을 요구하면 CIO가 revision을 올려 수정하고, 변경된 exact draft를 두 역할 모두 다시 검토한다. substantive numeric change 뒤 이전 ACCEPT를 재사용하지 않는다. 저장되거나 user-approved인 정책도 이 stage-2 검토를 거치며, CIO가 숫자를 수정한 revision은 사용자가 다시 승인하지 않는 한 `source=user_approved`를 유지할 수 없다. `BLOCK` 또는 hard data-quality `FAIL`이면 `RECOMMENDATION_NOT_GENERATED`로 끝낸다. `policy_review_status=ACCEPTED`와 `reviewers=[portfolio_risk_quant, red_team_quant]`는 사용자-facing orchestration disclosure이며 암호학적 검증이나 결정론적 엔진 attestation이 아니다. 이를 검증된 것처럼 가장한 필드로 policy 또는 엔진 JSON에 삽입하지 않는다.

7. 이 review loop가 portfolio normalizer의 decision-age window보다 오래 걸릴 수 있으므로, research evidence를 다시 수집하지 말고 계산 직전에 holdings, prices, FX를 다시 수집·정규화하는 한 번의 최종 refresh만 수행한다. 현재 보유 또는 제안 target 중 하나라도 미국 종목이면 초기 보유가 KRW-only였더라도 명시적 USD/KRW FX와 source/as-of를 포함한다. `decisionAsOf`는 이 final planning refresh에서 late-bind하며, planning snapshot과 함께 갱신할 수 있는 유일한 policy 값이다. 이는 ACCEPT된 allocation-semantic revision을 바꾸지 않는다. 다른 policy field/value—target, band, cap, quantity step, exclusion, tolerance 포함—가 바뀌면 revision을 올리고 두 reviewer의 Stage-2 검토를 다시 받아야 한다. 실제 instrument identity는 upstream에서 검증·출처 공개해야 한다. 엔진은 ticker 문법, price key, portfolio/policy/reference-price와 제출된 typed identity evidence의 구조·일관성만 검사하며 실제 상장 종목 identity를 인증하지 않는다.

8. 두 reviewer가 같은 final policy revision에 `ACCEPT`했고 최종 planning snapshot이 준비된 경우에만 결정론적 계산을 실행한다:

```bash
uv run python scripts/rebalance.py plan \\
  --portfolio-json "$run_dir/portfolio.normalized.json" \\
  --policy-json "$run_dir/policy.json" \\
  --output "$run_dir/scenario.json"
```

정규화 포트폴리오에 현재 보유와 신규 후보의 동기화 가격이 모두 없으면 optional `--reference-prices-json "$run_dir/reference-prices.json"`을 추가한다.
positive proposed addition이 하나라도 있으면 별도 `--instrument-identities-json "$run_dir/instrument-identities.json"`을 추가한다. 이 파일은 policy approval의 일부가 아니며 엔진의 구조 검사는 provider authentication을 뜻하지 않는다.

9. 결과 status가 `ADVISORY_SCENARIO` 또는 `NO_ACTION`일 때만 엔진이 산출한 positive/negative quantity adjustments, 반올림, 잔여금액을 제시한다. Decimal string 수량을 binary float로 변환하지 않는다. `RECOMMENDATION_NOT_GENERATED`이면 `수량 미산출`이라고 명시하고 blocker를 설명하며 null/누락 수량을 0주로 바꾸지 않는다. 성공한 계산의 실제 0 delta만 `HOLD`다.

10. 사용자가 지시만 간결하게 요청하면 검증된 BUY/SELL/HOLD 조정표를 먼저 제시하고 필수 가정과 경고를 짧게 덧붙인다. 최종 결과에는 `policy_source`, `policy_approval_status`, 검증된 `policy_constraints`와 field provenance, `engine_safety_limits`, user-facing `policy_review_status`, `reviewers`, upstream instrument-identity provenance와 한계, `planning_snapshot`, evidence/FX 시각, 반대 근거, 데이터 제한, 엔진 status, `recommendation_generated`, `execution_authorized=false`, `orders_submitted=false`, `requires_human_approval=true`, `non_executable=true`, run artifact 경로를 포함한다. 어떤 경우에도 broker order payload, limit price, time-in-force 또는 주문 제출 절차를 만들지 않는다."""

    if is_portfolio_oversight_request(request):
        if (
            SCHEDULE_ADVICE_PATTERN.search(request)
            or SCHEDULE_NEGATION_PATTERN.search(request)
            or EXPLANATION_PATTERN.search(request)
            or CADENCE_GUIDANCE_PATTERN.search(request)
            or not OVERSIGHT_DATA_PATTERN.search(request)
        ):
            return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet`의 `$stocksnet-portfolio-oversight`를 사용해 포트폴리오 리밸런싱의 개념이나 적절한 점검 주기를 설명한다. 이것은 수량 계산이나 리밸런싱 실행 요청이 아니다.

1. 티커를 해소하거나 포트폴리오, 시세, FX, 뉴스 API를 호출하지 않는다. 사용자가 단순 설명이나 빈도 조언을 받기 위해 계좌 정보를 제공할 필요는 없다.
2. 장기 포트폴리오의 기본 운영 모델인 daily exception monitoring, monthly drift review, quarterly specialist review, event-driven escalation을 구분한다. 개장 시각 모니터링과 실제 거래 빈도를 동일시하지 않는다.
3. 사용자의 표현과 제약에 맞춰 가장 단순한 말로 답한다. 주기를 문의한 것만으로 자동화나 예약 작업을 만들지 않으며, 실제 스케줄 생성은 사용자가 명시적으로 요청할 때만 한다.
4. 주문을 제출·준비·내보내기·수정·취소하지 않는다. 특정 포트폴리오 조정안이나 수량이 필요하면 별도의 `rebalance-consult`가 필요하다고 짧게 안내할 수 있다."""

        return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet`의 `$stocksnet-portfolio-oversight`를 사용해 현재 포트폴리오의 보유내역, 성과, 상태 또는 모니터링 결과를 검토한다. 이것은 리밸런싱 수량 요청이 아니므로 티커 해소나 `scripts/rebalance.py` 계산으로 우회하지 않는다.

1. `AGENTS.md`와 스킬에서 가장 작은 monitoring/review mode를 고른다. 로컬 연동이 가능하면 필요한 포트폴리오 데이터만 read-only로 가져오고, private payload는 ignored owner-only run path에 보관하며 답변에 원문 전체를 노출하지 않는다.
2. 수익률이나 상태 판단에 필요한 로컬 결정론적 workflow를 직접 실행한다. 사용자에게 명령 목록만 넘기지 않는다. 누락 API와 오래된 데이터는 coverage/freshness limit로 밝힌다.
3. 사용자가 실제 매수·매도나 수량을 요청하지 않은 한 정책을 발명하거나 `rebalance-consult`를 실행하지 않는다. 주문을 제출·준비·내보내기·수정·취소하지 않는다."""

    resolved_resolution = resolution or resolve_ticker(request, online=False)
    resolved = ticker or resolved_resolution.ticker
    target = resolved or "<RESOLVE_TICKER>"
    shell_request = shlex.quote(request)
    resolution_step = (
        "티커 해소 결과: "
        f"`{resolved}` (method={resolved_resolution.method}, "
        f"confidence={resolved_resolution.confidence}, query=`{resolved_resolution.query}`)"
        if resolved
        else f"""티커가 아직 확정되지 않았다. 먼저 사용자 문장에서 회사명을 추출하고 공개 심볼 검색으로 EODHD 형식 티커를 확정한다. 검색 쿼리 후보는 `{resolved_resolution.query}`다.

```bash
uv run python scripts/agent_prompt.py {shell_request} --print-resolution
```

해소 결과가 여러 개이면 상장시장, 보통주/ADR/ETF 여부, 사용자 의도와 일치하는 회사를 확인한 뒤 `<RESOLVE_TICKER>`를 교체한다. 그래도 불명확하면 사용자에게 티커나 거래소를 한 번만 확인한다."""
    )
    use_parallel = True if parallel_subagents is None else parallel_subagents
    role_step = (
        """3. 기본 모드는 병렬 role review다. 이 프로젝트의 사용자는 자연어 투자/발굴 요청에 대해 project subagent 사용을 standing authorization으로 승인했다. 따라서 사용자가 매번 "서브에이전트 사용"이라고 말하지 않아도, Codex subagent 도구가 사용 가능하면 다음 역할을 독립 컨텍스트로 병렬 실행한다. 단, 데이터 수집은 메인 컨텍스트에서 한 번만 수행하고 같은 JSON evidence를 각 역할에 공유한다. 각 subagent가 EODHD, Fed/FRED, 뉴스, 포트폴리오 API를 중복 호출하지 않게 한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 subagent는 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `source_status`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks를 낸다. 모든 deterministic 뉴스는 인증된 provenance envelope가 생길 때까지 monitor-only이고 `recommended_weight_impact=0`이다. 다른 `recommended_weight_impact`도 검증되지 않은 research signal일 뿐이며, 데이터 품질·레드팀·포트폴리오 제약을 방향성 점수로 합산하지 않는다. 구조화 필드는 감사 가능한 요약일 뿐이며, 각 subagent는 출처와 불확실성을 보존하는 범위에서 자유롭게 의견, 반론, 추가 점검 필요 사항을 서술한다. active Codex surface나 도구 정책이 subagent 호출을 차단하면 같은 역할을 직렬로 시뮬레이션하고 그 제한을 최종 답변에 명시한다."""
        if use_parallel
        else """3. 직렬 역할 검토 모드다. subagent 도구를 호출하지 않는다. 대신 단일 컨텍스트에서 같은 JSON evidence를 재사용해 다음 역할을 직렬로 시뮬레이션한다:
   - data_quality_quant
   - macro_fed_quant
   - price_technical_quant
   - fundamental_valuation_quant
   - news_event_quant
   - portfolio_risk_quant
   - red_team_quant

4. 각 역할은 `PortfolioDecision.packets`, 원천 데이터 품질, 누락 데이터, `news.analysis`, `source_status`, `supplemental_source_status`, Fed/FRED evidence를 근거로 stance/confidence/risks를 낸다. 모든 deterministic 뉴스는 인증된 provenance envelope가 생길 때까지 monitor-only이고 `recommended_weight_impact=0`이다. 다른 `recommended_weight_impact`도 검증되지 않은 research signal일 뿐이며, 데이터 품질·레드팀·포트폴리오 제약을 방향성 점수로 합산하지 않는다. 구조화 필드는 감사 가능한 요약일 뿐이며, 각 역할은 출처와 불확실성을 보존하는 범위에서 자유롭게 의견, 반론, 추가 점검 필요 사항을 서술한다. 외부 API와 웹 검색은 중복 호출하지 않는다."""
    )
    if resolved_resolution.method == "discovery_request" and not ticker:
        return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet` 프로젝트를 fully utilize해서 source-driven 종목 discovery와 후속 read-only 투자 의견을 제시한다. 이 요청은 단일 티커 분석이 아니다. `AI` 같은 테마 단어를 `AI.US` 티커로 오인하지 않는다. 주문 실행은 금지한다.

1. 저장소 지침과 문서를 확인한다:
   - AGENTS.md
   - docs/agent-operating-model.md
   - docs/news-sources.md
   - docs/advisory-agent-architecture.md

2. 자연어 요청을 그대로 넘겨 후보를 발굴한다. 비밀값은 출력하지 않는다. 소스 실패는 coverage limit으로 기록한다:

```bash
run_dir="data/advisory-runs/$(date -u +%Y%m%dT%H%M%SZ)-discovery"
mkdir -p "$run_dir"
uv run python scripts/news_sources.py discover \\
  --sources all \\
  --request {shell_request} \\
  --output "$run_dir/discovery.json"
```

3. `$run_dir/discovery.json`에서 `metadata.scoring.themes`, `source_summary`, `source_status`, `candidates[].theme_fit`, `rejected_candidates`를 먼저 감사한다. `theme_mismatch`, `single_source`, `social_only`, `no_trusted_source`, `instrument_unverified`는 방향성 신호가 아니라 신뢰도와 후보 채택 제한이다.

4. 테마와 출처 게이트를 통과한 상위 후보만 같은 evidence 수집 경로로 분석한다. 후보별로 EODHD, Fed/FRED, 보조 뉴스 소스를 한 번만 수집하고 같은 JSON을 역할 에이전트에 공유한다:

```bash
uv run python scripts/advisor.py analyze TICKER.US \\
  --fetch-eodhd \\
  --fetch-fed \\
  --fetch-news-sources stocktwits reddit telegram gdelt sec rss \\
  --news-source-days 14 \\
  --news-source-limit 20 \\
  --format json > "$run_dir/TICKER.advisory.json"
```

5. 이 프로젝트의 사용자는 자연어 투자/발굴 요청에 대해 project subagent 사용을 standing authorization으로 승인했다. Codex subagent 도구가 사용 가능하면 사용자가 매번 "서브에이전트 사용"이라고 말하지 않아도 data_quality_quant, macro_fed_quant, price_technical_quant, fundamental_valuation_quant, news_event_quant, portfolio_risk_quant, red_team_quant를 후보별 공유 evidence로 병렬 실행한다. 각 역할은 구조화 필드를 감사 요약으로 사용하되 출처, 반론, 불확실성을 보존해 자유롭게 의견을 쓴다. 가능한 경우 각 역할의 원문 리뷰를 `$run_dir/agent_reviews/ROLE-TICKER.md`에 남긴다. active Codex surface나 도구 정책이 차단하면 같은 역할을 직렬로 시뮬레이션하고 그 제한을 최종 답변에 명시한다.

6. 마지막에 portfolio_cio_quant 또는 메인 에이전트가 후보별 research rating/confidence를 종합한다. 이 discovery 경로는 종목 리서치이므로 모든 후보의 action은 `no_trade`, trade gate는 `NO_TRADE`, position delta와 max position은 null이어야 한다. 포트폴리오 수량 자문은 별도의 `rebalance-consult`와 결정론적 feasibility 경로에서만 수행한다. 후보를 왜 검토 또는 제외했는지, 출처, 실패한 소스의 영향, 반대 근거, 데이터 공백, `requires_human_approval=true`를 기록한다."""
    return f"""사용자 요청: {request}

목표: `/Users/hyeon/projects/stocksnet` 프로젝트를 fully utilize해서 {target}에 대한 read-only 투자 의견을 제시한다. 주문 실행은 금지한다. 인간 사용자는 보통 스크립트를 직접 실행하지 않고 자연어로 요청하므로, 실행 가능한 로컬 workflow는 에이전트가 직접 실행하고 결과를 해석한다. 명령 목록만 사용자에게 넘기는 방식으로 끝내지 않는다.

0. 티커를 먼저 확정한다:
   {resolution_step}

1. 저장소 지침과 문서를 확인한다:
   - AGENTS.md
   - docs/advisory-agent-architecture.md
   - docs/news-sources.md
   - docs/fed-agent.md
   - docs/eodhd-agent.md

2. 가능한 데이터 수집을 실행한다. 비밀값은 출력하지 않는다. API 키가 없는 소스는 실패가 아니라 coverage limit으로 기록한다:

```bash
run_dir="data/advisory-runs/$(date -u +%Y%m%dT%H%M%SZ)-{target}"
mkdir -p "$run_dir"
uv run python scripts/advisor.py analyze {target} \\
  --fetch-eodhd \\
  --fetch-fed \\
  --fetch-news-sources stocktwits reddit telegram gdelt sec rss \\
  --news-source-days 14 \\
  --news-source-limit 20 \\
  --format json > "$run_dir/advisory.json"
```

현재 보유 비중, 매수 가능 여부, 포트폴리오 영향, 리밸런싱을 묻는 요청이면 위 명령에 `--fetch-portfolio`를 추가해 한 번만 수집한다. 일반 기업 리서치 요청에는 사전 동의 없이 개인 포트폴리오를 불필요하게 조회하지 않으며, 포트폴리오가 없으면 정확한 sizing을 차단한다.

{role_step}

5. 마지막에 portfolio_cio_quant 또는 메인 에이전트가 종합한다:
   - deterministic 결과의 `decision_status=research_only`, `action=no_trade`, null sizing을 우회하지 않는다
   - 이 단일종목 research 경로의 position delta/max position은 null로 유지한다
   - 검증된 상장증권 슬리브의 portfolio allocation이나 수량 요청은 `$stocksnet-portfolio-oversight`의 `rebalance-consult` 및 별도 `scripts/rebalance.py` validator로만 처리하고, 이 packet에서 entry 수량을 만들지 않는다
   - 핵심 근거와 반대 근거
   - 데이터 공백과 신뢰도 제한
   - 출처 표기와 실패한 소스가 판단에 미치는 영향
   - `requires_human_approval=true`
   - run artifact 경로: `$run_dir`

6. 사용자가 수동 기사나 리포트 요약을 제공했으면 에이전트가 먼저 JSONL로 넣고 `--manual-news-json`으로 병합한다:

```bash
uv run python scripts/news_sources.py manual-article {target} \\
  --title "수동 입력 제목" \\
  --content "사용자가 직접 작성한 요약" \\
  --publisher "WSJ / Economist / company IR / other" \\
  --sentiment 0.0 \\
  --output-jsonl data/manual-notes.jsonl
```

최종 답변은 한국어로 작성하고, 실행한 workflow 결과와 데이터 공백을 요약한다. 자동 매매가 아니라 리서치/자문 의견임을 명확히 한다.
"""
