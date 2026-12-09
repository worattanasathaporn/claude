"""Turn raw items into one bullish/bearish share per asset."""
import math
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from . import config
from .sentiment import BEARISH, BULLISH, NEUTRAL, score

CONSENSUS, LEANING, SPLIT, INSUFFICIENT = "consensus", "leaning", "split", "insufficient"


@dataclass
class ChannelResult:
    bullish: int = 0             # item counts
    bearish: int = 0
    neutral: int = 0
    bull_weight: float = 0.0     # trust-weighted
    bear_weight: float = 0.0

    @property
    def opinions(self):
        return self.bullish + self.bearish

    @property
    def bull_share(self):
        total = self.bull_weight + self.bear_weight
        return self.bull_weight / total if total else None


@dataclass
class AssetResult:
    asset: config.Asset
    channels: dict = field(default_factory=dict)   # channel -> ChannelResult
    bull_share: float | None = None                # combined, 0..1
    direction: str = NEUTRAL
    majority_share: float | None = None            # share held by the majority side
    margin: float | None = None                    # approx. 95% margin of error
    verdict: str = INSUFFICIENT
    channels_used: tuple = ()
    channels_agree: bool = True
    items: list = field(default_factory=list)      # labelled, relevant, deduplicated

    @property
    def opinions(self):
        return sum(self.channels[c].opinions for c in self.channels_used)


def _is_trusted(outlet):
    outlet = outlet.lower()
    return any(name in outlet for name in config.TRUSTED_OUTLETS)


def prepare(asset, items, hours, now=None):
    """Filter to the time window and to relevant items and deduplicate. Does not label."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    keywords = re.compile(asset.keywords, re.I)
    exclude = re.compile(asset.exclude, re.I) if asset.exclude else None
    out, seen = [], set()
    for item in sorted(items, key=lambda i: i.published or now, reverse=True):
        if item.published and item.published < cutoff:
            continue
        if item.channel == "news":
            if not keywords.search(item.text) or (exclude and exclude.search(item.text)):
                continue
            key = re.sub(r"[^a-z0-9]", "", item.text.lower())   # same headline, many outlets
            item.weight = 1.0 if _is_trusted(item.outlet) else config.OTHER_OUTLET_WEIGHT
        else:
            key = "@" + item.author                             # one vote per account (latest post)
        if not key or key in seen:
            continue
        seen.add(key)
        if item.label is not None and not item.labeled_by:
            item.labeled_by = "author"
        out.append(item)
    return out


def label_with_lexicon(asset, items):
    """Label every item that has no label yet. Returns how many it labelled."""
    todo = [i for i in items if i.label is None]
    for item in todo:
        item.label, item.labeled_by = score(item.text, asset.lexicon)[0], "lexicon"
    return len(todo)


def aggregate(asset, items, threshold=0.8):
    result = AssetResult(asset=asset, items=items)
    for item in items:
        ch = result.channels.setdefault(item.channel, ChannelResult())
        if item.label == BULLISH:
            ch.bullish += 1
            ch.bull_weight += item.weight
        elif item.label == BEARISH:
            ch.bearish += 1
            ch.bear_weight += item.weight
        else:
            ch.neutral += 1

    used = [c for c, r in result.channels.items() if r.opinions >= config.MIN_OPINIONS_PER_CHANNEL]
    result.channels_used = tuple(sorted(used))
    if not used:
        return result

    total_weight = sum(config.CHANNEL_WEIGHTS[c] for c in used)
    p = sum(config.CHANNEL_WEIGHTS[c] * result.channels[c].bull_share for c in used) / total_weight
    n = result.opinions
    result.bull_share = p
    result.direction = BULLISH if p >= 0.5 else BEARISH
    result.majority_share = max(p, 1 - p)
    result.margin = 1.96 * math.sqrt(p * (1 - p) / n)
    result.channels_agree = len({result.channels[c].bull_share >= 0.5 for c in used}) == 1

    if n < config.MIN_OPINIONS_TOTAL:
        result.verdict = INSUFFICIENT
    elif result.majority_share >= threshold and result.channels_agree:
        result.verdict = CONSENSUS
    elif result.majority_share >= 0.6:
        result.verdict = LEANING
    else:
        result.verdict = SPLIT
    return result
