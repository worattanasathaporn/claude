"""Assets, data sources and tuning knobs. Edit this file to add assets or outlets."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Asset:
    key: str
    name: str
    news_queries: tuple          # Google News search queries
    keywords: str                # regex a headline must match to count for this asset
    stocktwits: tuple = ()       # StockTwits symbols
    yahoo: tuple = ()            # Yahoo Finance tickers (headline RSS)
    feeds: tuple = ()            # keys of FEEDS
    gdelt: str = ""              # GDELT DOC query
    exclude: str = ""            # regex that disqualifies a headline
    lexicon: str = "default"     # sentiment profile, see sentiment.py
    fear_greed: bool = False     # show the crypto Fear & Greed index as context


ASSETS = {
    "btc": Asset(
        key="btc", name="Bitcoin (BTC)",
        news_queries=("bitcoin", "BTC price"),
        keywords=r"\b(bitcoin|btc)\b",
        stocktwits=("BTC.X",), yahoo=("BTC-USD",), feeds=("cointelegraph",),
        gdelt="(bitcoin OR btc)", fear_greed=True,
    ),
    "eth": Asset(
        key="eth", name="Ethereum (ETH)",
        news_queries=("ethereum", "ETH price"),
        keywords=r"\b(ethereum|eth|ether)\b",
        stocktwits=("ETH.X",), yahoo=("ETH-USD",), feeds=("cointelegraph",),
        gdelt="(ethereum OR ether)", fear_greed=True,
    ),
    "gold": Asset(
        key="gold", name="ทองคำ (Gold)",
        news_queries=("gold price", "gold futures XAU"),
        keywords=r"\b(gold|xau|xauusd|bullion)\b",
        exclude=r"\b(medal|medals|olympi\w*|golden globes?|gold coast|gold cup)\b",
        stocktwits=("GLD",), yahoo=("GC=F", "GLD"),
        gdelt='("gold price" OR "gold prices" OR bullion)', lexicon="gold",
    ),
    "us_stocks": Asset(
        key="us_stocks", name="หุ้นอเมริกา (US stocks)",
        news_queries=("stock market Wall Street", "S&P 500 Nasdaq"),
        keywords=r"(\bstocks?\b|wall street|s&p|nasdaq|\bdow\b|equit(y|ies)|\bshares\b)",
        stocktwits=("SPY", "QQQ"), yahoo=("^GSPC", "SPY"),
        feeds=("cnbc_finance", "marketwatch"),
        gdelt='("wall street" OR "S&P 500" OR nasdaq)',
    ),
}

# General RSS feeds: key -> (url, outlet name). Headlines are filtered by Asset.keywords.
FEEDS = {
    "cointelegraph": ("https://cointelegraph.com/rss", "Cointelegraph"),
    "cnbc_finance": ("https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664", "CNBC"),
    "marketwatch": ("https://feeds.content.dowjones.io/public/rss/mw_topstories", "MarketWatch"),
}

# Google News editions queried for each asset (English-language, several regions).
GOOGLE_NEWS_EDITIONS = (("en-US", "US"), ("en-GB", "GB"), ("en-IN", "IN"), ("en-SG", "SG"))

# Outlets counted at full weight; headlines from anything else count OTHER_OUTLET_WEIGHT.
# Matched as a lowercase substring of the outlet name or domain.
TRUSTED_OUTLETS = (
    "reuters", "bloomberg", "associated press", "apnews", "ap news", "bbc", "cnbc",
    "wall street journal", "wsj", "financial times", "ft.com", "new york times", "nytimes",
    "the economist", "marketwatch", "barron", "yahoo finance", "forbes", "fortune",
    "business insider", "nikkei", "the guardian", "cnn", "investing.com", "morningstar",
    "kitco", "coindesk", "cointelegraph", "the block", "decrypt", "investopedia",
    "seeking alpha", "motley fool", "fxstreet", "economic times", "business standard",
    "straits times", "bangkok post",
)
OTHER_OUTLET_WEIGHT = 0.5

# StockTwits credibility filter: one vote per account, and the account must look real.
SOCIAL_MIN_FOLLOWERS = 5
SOCIAL_MAX_CASHTAGS = 4      # posts tagging more tickers than this are treated as spam
STOCKTWITS_PAGES = 3         # 30 posts per page

# How the two channels are combined into one number.
CHANNEL_WEIGHTS = {"news": 0.5, "social": 0.5}
MIN_OPINIONS_PER_CHANNEL = 10   # a channel with fewer opinionated items is ignored
MIN_OPINIONS_TOTAL = 30         # below this no consensus is ever declared

# Claude API labelling of news headlines (see labeler.py).
CLAUDE_MODEL = "claude-opus-5-5"
CLAUDE_EFFORT = "low"            # classification needs little reasoning
CLAUDE_FALLBACKS = True          # set False for models without server-side fallbacks (e.g. Haiku)
CLAUDE_BATCH_SIZE = 40           # headlines per request
CLAUDE_CONCURRENCY = 4
LABEL_CACHE_DAYS = 7
