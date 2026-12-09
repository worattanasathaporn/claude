"""Fetchers. Each returns a list of Item; network/parse errors propagate to the caller."""
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, quote_plus

from . import config, net
from .sentiment import BEARISH, BULLISH


@dataclass
class Item:
    asset: str
    channel: str                 # "news" | "social"
    source: str                  # which fetcher produced it
    outlet: str                  # publisher name, or social platform
    text: str
    url: str = ""
    published: datetime | None = None
    label: str | None = None     # sentiment declared by the author, if any
    author: str = ""
    labeled_by: str = ""         # "author" | "claude" | "lexicon"
    weight: float = 1.0


def _parse_rss(raw):
    """Yield (title, link, published, outlet) for every <item> in an RSS document."""
    root = ET.fromstring(raw)
    for node in root.iter("item"):
        title = (node.findtext("title") or "").strip()
        if not title:
            continue
        published = None
        try:
            published = parsedate_to_datetime(node.findtext("pubDate") or "")
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
        yield title, (node.findtext("link") or "").strip(), published, (node.findtext("source") or "").strip()


def google_news(asset, hours):
    days = max(1, round(hours / 24))
    items = []
    for query in asset.news_queries:
        for hl, gl in config.GOOGLE_NEWS_EDITIONS:
            url = (f"https://news.google.com/rss/search?q={quote_plus(query)}+when:{days}d"
                   f"&hl={hl}&gl={gl}&ceid={gl}:en")
            for title, link, published, outlet in _parse_rss(net.get(url)):
                # Google appends " - Outlet" to every title
                if outlet and title.endswith(" - " + outlet):
                    title = title[: -len(outlet) - 3]
                items.append(Item(asset.key, "news", "google_news", outlet, title, link, published))
    return items


def yahoo_finance(asset, hours):
    items = []
    for ticker in asset.yahoo:
        url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote(ticker)}&region=US&lang=en-US"
        for title, link, published, _ in _parse_rss(net.get(url)):
            items.append(Item(asset.key, "news", "yahoo_finance", "Yahoo Finance", title, link, published))
    return items


def rss_feeds(asset, hours):
    items = []
    for key in asset.feeds:
        url, outlet = config.FEEDS[key]
        for title, link, published, _ in _parse_rss(net.get(url)):
            items.append(Item(asset.key, "news", f"rss:{key}", outlet, title, link, published))
    return items


_gdelt_lock = threading.Lock()
_gdelt_last = [0.0]


def gdelt(asset, hours):
    """Global news index. GDELT allows one request every 5 seconds, so calls are serialized."""
    if not asset.gdelt:
        return []
    url = ("https://api.gdeltproject.org/api/v2/doc/doc?query="
           + quote(f"{asset.gdelt} sourcelang:english")
           + f"&mode=artlist&format=json&maxrecords=100&sort=datedesc&timespan={int(hours)}h")
    with _gdelt_lock:
        wait = 6 - (time.monotonic() - _gdelt_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            raw = net.get(url, retries=0)
        finally:
            _gdelt_last[0] = time.monotonic()
    try:
        data = json.loads(raw)
    except ValueError:
        raise RuntimeError("GDELT refused the request: " + raw[:60].decode("utf-8", "replace").strip())
    items = []
    for art in data.get("articles", []):
        published = None
        try:
            published = datetime.strptime(art.get("seendate", ""), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            pass
        items.append(Item(asset.key, "news", "gdelt", art.get("domain", ""), art.get("title", ""),
                          art.get("url", ""), published))
    return items


_CASHTAG = re.compile(r"\$[A-Za-z][A-Za-z.]*")
_URL = re.compile(r"https?://\S+")


def stocktwits(asset, hours):
    """Posts from StockTwits symbol streams. Authors can tag a post Bullish/Bearish themselves."""
    items = []
    for symbol in asset.stocktwits:
        cursor = ""
        for _ in range(config.STOCKTWITS_PAGES):
            data = json.loads(net.get(f"https://api.stocktwits.com/api/2/streams/symbol/{quote(symbol)}.json{cursor}"))
            for msg in data.get("messages", []):
                body = msg.get("body") or ""
                user = msg.get("user") or {}
                if user.get("followers", 0) < config.SOCIAL_MIN_FOLLOWERS:
                    continue
                if len(_CASHTAG.findall(body)) > config.SOCIAL_MAX_CASHTAGS:
                    continue
                declared = ((msg.get("entities") or {}).get("sentiment") or {}).get("basic")
                label = {"Bullish": BULLISH, "Bearish": BEARISH}.get(declared)
                published = None
                try:
                    published = datetime.strptime(msg["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                except (KeyError, ValueError):
                    pass
                items.append(Item(
                    asset.key, "social", "stocktwits", "StockTwits",
                    _URL.sub(" ", _CASHTAG.sub(" ", body)).strip(),
                    f"https://stocktwits.com/message/{msg.get('id')}", published, label,
                    author=str(user.get("username", "")),
                ))
            more = data.get("cursor") or {}
            if not more.get("more") or not more.get("max"):
                break
            cursor = f"?max={more['max']}"
    return items


def crypto_fear_greed():
    """alternative.me Crypto Fear & Greed index: (value 0-100, classification)."""
    row = json.loads(net.get("https://api.alternative.me/fng/?limit=1"))["data"][0]
    return int(row["value"]), row["value_classification"]


FETCHERS = {
    "google_news": google_news,
    "yahoo_finance": yahoo_finance,
    "rss_feeds": rss_feeds,
    "gdelt": gdelt,
    "stocktwits": stocktwits,
}
