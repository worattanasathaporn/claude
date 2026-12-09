"""Lexicon-based bullish/bearish scoring for English headlines and posts.

Deliberately simple and transparent: every label can be explained by the words that
triggered it. It does not understand sarcasm, questions or context.
"""
import re

BULLISH, BEARISH, NEUTRAL = "bullish", "bearish", "neutral"


def _forms(word):
    """surge -> surge, surges, surged, surging"""
    if word.endswith("e"):
        return {word, word + "s", word + "d", word[:-1] + "ing"}
    if word.endswith(("sh", "ch", "s", "x")):
        return {word, word + "es", word + "ed", word + "ing"}
    return {word, word + "s", word + "ed", word + "ing"}


def _expand(verbs, extra):
    out = set(extra.split())
    for v in verbs.split():
        out |= _forms(v)
    return out


BULL_WORDS = _expand(
    "surge soar rally jump gain rise climb rebound recover boom advance outperform "
    "beat accumulate strengthen skyrocket approve adopt rocket",
    # bare "upgrade" is left out: in crypto it usually means a network upgrade
    "upgrades upgraded rose risen bullish bull bulls breakout uptrend upside optimism optimistic inflow "
    "inflows ath moon mooning hodl buy buying bought strong stronger robust growth "
    "profit profits win wins upbeat tailwind recovery approval adoption topped tops",
)
BEAR_WORDS = _expand(
    "plunge crash slump tumble fall sink slide decline dump collapse plummet tank "
    "weaken downgrade miss warn fear lose liquidate slash drag retreat struggle falter "
    "stall wobble",
    "fell fallen sank sunk slid lost drop drops dropped dropping dip dips dipped bearish "
    "bear bears selloff sell selling sold downtrend downside pessimism pessimistic "
    "outflow outflows recession crisis panic bubble loss losses weak weaker lowest hack "
    "hacked exploit scam fraud lawsuit ban bans banned crackdown liquidation "
    "liquidations rekt bankruptcy bankrupt default headwind turmoil rout woes worries "
    "worry worried risk risks trouble bloodbath capitulation correction",
)
# Phrases are matched first, count double, and are removed before single words are scored.
BULL_PHRASES = (
    "all-time high", "all time high", "record high", "new high", "rate cuts", "rate cut",
    "price target raised", "raises price target", "raises target", "risk-on",
    "short squeeze", "buy the dip", "to the moon", "bull market", "etf inflows",
)
BEAR_PHRASES = (
    "all-time low", "all time low", "record low", "new low", "rate hikes", "rate hike",
    "death cross", "risk-off", "cuts price target", "price target cut", "cuts target",
    "bear market", "sell-off", "sell off", "rug pull", "margin call", "wipes out",
    "wiped out", "under pressure", "bull trap", "dead cat",
)
NEGATIONS = set("not no never without fails fail failed unlikely cannot isn't doesn't "
                "won't didn't can't don't wasn't aren't".split())

# Gold is a safe haven: macro fear is not bearish for it, and it trades against the dollar.
_GOLD_NOT_BEARISH = _forms("fear") | set(
    "recession crisis panic risk risks worries worry worried turmoil trouble".split())
PROFILES = {
    "default": (BULL_WORDS, BEAR_WORDS, BULL_PHRASES, BEAR_PHRASES),
    "gold": (
        BULL_WORDS, BEAR_WORDS - _GOLD_NOT_BEARISH,
        BULL_PHRASES + ("safe haven", "safe-haven", "haven demand", "central bank buying",
                        "weak dollar", "weaker dollar", "dollar weakens", "dollar falls",
                        "dollar slips", "dollar drops", "yields fall", "yields drop"),
        BEAR_PHRASES + ("strong dollar", "stronger dollar", "dollar strengthens",
                        "dollar rises", "dollar gains", "dollar climbs", "yields rise",
                        "yields climb", "yields jump"),
    ),
}

_TOKEN = re.compile(r"[a-z][a-z'&-]*")


def score(text, profile="default"):
    """Return (label, score). score > 0 is bullish, < 0 bearish."""
    bull_words, bear_words, bull_phrases, bear_phrases = PROFILES[profile]
    text = text.lower().replace("’", "'")
    total = 0
    for phrases, sign in ((bull_phrases, 2), (bear_phrases, -2)):
        for phrase in phrases:
            n = text.count(phrase)
            if n:
                total += sign * n
                text = text.replace(phrase, " ")
    tokens = _TOKEN.findall(text)
    for i, tok in enumerate(tokens):
        sign = 1 if tok in bull_words else -1 if tok in bear_words else 0
        if sign and NEGATIONS.intersection(tokens[max(0, i - 3):i]):
            sign = -sign
        total += sign
    label = BULLISH if total > 0 else BEARISH if total < 0 else NEUTRAL
    return label, total
