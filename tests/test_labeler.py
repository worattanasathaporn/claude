import json
import os
import tempfile
import unittest
from types import SimpleNamespace

from crowdpulse import config
from crowdpulse.labeler import ClaudeLabeler
from crowdpulse.sources import Item

try:
    import anthropic  # noqa: F401
except ImportError:
    anthropic = None

BTC = config.ASSETS["btc"]


def items(n):
    return [Item("btc", "news", "test", "Reuters", f"Bitcoin headline {i}") for i in range(n)]


class FakeClient:
    """Stands in for anthropic.Anthropic(); answers every headline with `label`."""

    def __init__(self, label="bearish", drop_ids=(), stop_reason="end_turn"):
        self.label, self.drop_ids, self.stop_reason = label, drop_ids, stop_reason
        self.requests = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append(request)
        sent = json.loads(request["messages"][0]["content"].split("Headlines:\n", 1)[1])
        labels = [{"id": h["id"], "label": self.label} for h in sent if h["id"] not in self.drop_ids]
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text=json.dumps({"labels": labels}))],
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
        )


@unittest.skipIf(anthropic is None, "anthropic SDK not installed")
class ClaudeLabelerTest(unittest.TestCase):
    def test_labels_in_batches(self):
        client = FakeClient()
        labeler = ClaudeLabeler(client)
        batch = items(config.CLAUDE_BATCH_SIZE + 5)
        labeler.label(BTC, batch)
        self.assertEqual(len(client.requests), 2)
        self.assertTrue(all(i.label == "bearish" and i.labeled_by == "claude" for i in batch))
        self.assertEqual(labeler.stats["labeled"], len(batch))
        self.assertEqual(labeler.stats["input_tokens"], 200)
        request = client.requests[0]
        self.assertEqual(request["model"], config.CLAUDE_MODEL)
        self.assertEqual(request["output_config"]["format"]["type"], "json_schema")

    def test_missing_ids_stay_unlabelled(self):
        labeler = ClaudeLabeler(FakeClient(drop_ids=(2,)))
        batch = items(3)
        labeler.label(BTC, batch)
        self.assertEqual([i.label for i in batch], ["bearish", None, "bearish"])
        self.assertEqual(labeler.stats["failed"], 1)
        self.assertTrue(labeler.errors)

    def test_refusal_leaves_batch_unlabelled(self):
        labeler = ClaudeLabeler(FakeClient(stop_reason="refusal"))
        batch = items(3)
        labeler.label(BTC, batch)
        self.assertTrue(all(i.label is None for i in batch))
        self.assertEqual(labeler.stats["failed"], 3)

    def test_cache_skips_the_api(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cache.json")
            first = ClaudeLabeler(FakeClient(label="bullish"), path)
            first.label(BTC, items(3))
            first.save_cache()

            client = FakeClient(label="bearish")
            second = ClaudeLabeler(client, path)
            batch = items(4)
            second.label(BTC, batch)
            self.assertEqual([i.label for i in batch], ["bullish"] * 3 + ["bearish"])
            self.assertEqual((second.stats["cached"], second.stats["labeled"]), (3, 1))
            self.assertEqual(len(json.loads(client.requests[0]["messages"][0]["content"].split("Headlines:\n", 1)[1])), 1)


if __name__ == "__main__":
    unittest.main()
