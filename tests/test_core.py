import unittest
from datetime import datetime, timedelta, timezone

from crowdpulse import config
from crowdpulse.aggregate import CONSENSUS, INSUFFICIENT, LEANING, SPLIT, aggregate, prepare
from crowdpulse.sentiment import BEARISH, BULLISH, NEUTRAL, score
from crowdpulse.sources import Item

NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)
BTC = config.ASSETS["btc"]


def news(text, label=None, outlet="Reuters", age_h=1):
    return Item("btc", "news", "test", outlet, text, published=NOW - timedelta(hours=age_h), label=label)


def post(author, label):
    return Item("btc", "social", "test", "StockTwits", "x", published=NOW, label=label, author=author)


class SentimentTest(unittest.TestCase):
    def test_labels(self):
        cases = {
            "Bitcoin surges to all-time high as ETF inflows soar": BULLISH,
            "Bitcoin forecast: quantum computing fears drag BTC to $50,000": BEARISH,
            "Stocks tumble as recession worries mount": BEARISH,
            "Ethereum developers schedule next upgrade call": NEUTRAL,
            "Bitcoin fails to rally after Fed decision": BEARISH,
            "Analysts warn of bull trap in bitcoin": BEARISH,
            "Fed rate cut hopes lift Wall Street": BULLISH,
        }
        for text, want in cases.items():
            self.assertEqual(score(text)[0], want, text)

    def test_gold_profile(self):
        text = "Gold climbs as recession fears grow and dollar falls"
        self.assertEqual(score(text, "gold")[0], BULLISH)
        self.assertEqual(score("Gold slips as dollar strengthens", "gold")[0], BEARISH)
        # macro fear alone says nothing about gold
        self.assertEqual(score("Recession fears grip markets", "gold")[0], NEUTRAL)


class PrepareTest(unittest.TestCase):
    def test_filters_and_dedup(self):
        items = [
            news("Bitcoin rallies"), news("Bitcoin rallies!"),      # duplicate headline
            news("Bitcoin crashed", age_h=48),                       # outside window
            news("Apple shares rally"),                              # not about BTC
            post("a", BULLISH), post("a", BEARISH), post("b", BEARISH),
        ]
        out = prepare(BTC, items, 24, NOW)
        self.assertEqual([i.text for i in out if i.channel == "news"], ["Bitcoin rallies"])
        self.assertEqual(len([i for i in out if i.channel == "social"]), 2)

    def test_untrusted_outlet_weight(self):
        out = prepare(BTC, [news("Bitcoin rallies", outlet="Some Blog")], 24, NOW)
        self.assertEqual(out[0].weight, config.OTHER_OUTLET_WEIGHT)


class AggregateTest(unittest.TestCase):
    def run_case(self, news_bull, news_bear, social_bull, social_bear):
        items = ([news(f"Bitcoin n{i}", BULLISH) for i in range(news_bull)]
                 + [news(f"Bitcoin m{i}", BEARISH) for i in range(news_bear)]
                 + [post(f"u{i}", BULLISH) for i in range(social_bull)]
                 + [post(f"v{i}", BEARISH) for i in range(social_bear)])
        return aggregate(BTC, prepare(BTC, items, 24, NOW), 0.8)

    def test_consensus(self):
        r = self.run_case(45, 5, 40, 10)
        self.assertEqual((r.verdict, r.direction), (CONSENSUS, BULLISH))
        self.assertAlmostEqual(r.bull_share, 0.85)

    def test_leaning_and_split(self):
        self.assertEqual(self.run_case(35, 15, 35, 15).verdict, LEANING)
        self.assertEqual(self.run_case(26, 24, 25, 25).verdict, SPLIT)

    def test_channels_disagree_blocks_consensus(self):
        r = self.run_case(100, 0, 9, 11)   # combined 72.5% bullish, but social leans bearish
        self.assertFalse(r.channels_agree)
        self.assertNotEqual(r.verdict, CONSENSUS)

    def test_small_sample(self):
        self.assertEqual(self.run_case(5, 0, 4, 0).verdict, INSUFFICIENT)       # no usable channel
        r = self.run_case(12, 0, 3, 0)                                           # one thin channel
        self.assertEqual(r.verdict, INSUFFICIENT)
        self.assertEqual(r.channels_used, ("news",))


if __name__ == "__main__":
    unittest.main()
