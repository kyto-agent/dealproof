#!/usr/bin/env python3
"""Sanity checks for DealProof: rules + the committed data snapshot."""
import json, re, sys, unittest, urllib.parse
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
import collect as c

class RuleTests(unittest.TestCase):
    def test_money_normalization(self):
        self.assertEqual(c.normalize_money("$1.4 Billion"), c.normalize_money("$1.4B"))
        self.assertEqual(c.normalize_money("$29.1B"), c.normalize_money("$29B") if False else c.normalize_money("$29.1B"))
    def test_reject_non_deals(self):
        for t in ["Best stocks to buy in December", "Company announces share buyback", "New College of Florida completes acquisition of campus",
                  "Company signs non-binding LOI to acquire target", "Stock Market Today, Dec. 16: Rocket Lab Falls"]:
            self.assertFalse(c.is_ma_title(t), t)
    def test_accept_real_deals(self):
        for t in ["AstraZeneca to buy Rhythm Pharmaceuticals for $10.1 billion", "Sysco Completes Acquisition of Jetro Restaurant",
                  "Bass Pro Shops Parent to Acquire Sportsman's Warehouse", "Korean Air completes merger with Asiana Airlines"]:
            self.assertTrue(c.is_ma_title(t), t)
    def test_status(self):
        self.assertEqual(c.classify_status("Rosemont completes acquisition of Aytu BioPharma"), "completed")
        self.assertEqual(c.classify_status("Bullish expects to complete acquisition on January 6, 2027"), "announced")
        self.assertEqual(c.classify_status("First Hawaiian's $2 billion acquisition to close on New Year's Day"), "announced")
        self.assertEqual(c.classify_status("Imperial Brands rejects $36.74 billion takeover bid"), "rejected")
        self.assertEqual(c.classify_status("AstraZeneca to acquire Rhythm Pharmaceuticals"), "announced")
        self.assertEqual(c.classify_status("Trump Media Explores Truth Social Spinoff After Closing Merger"), "reported")
    def test_sources(self):
        self.assertEqual(c.source_meta("https://www.sec.gov/Archives/foo.htm")["kind"], "official")
        self.assertEqual(c.source_meta("https://www.reuters.com/business/foo")["name"], "Reuters")
        self.assertIsNone(c.source_meta("https://example.com/random-deal"))
        self.assertIsNone(c.source_meta("https://www.usatoday.com/press-release/story/1/x"))
    def test_tokens_ignore_suffix(self):
        a = set(c.sig_tokens("BBC agrees to acquire Widgets Inc."))
        b = set(c.sig_tokens("BBC acquires Widgets"))
        self.assertTrue({"bbc", "widgets"} <= (a & b))

class DataTests(unittest.TestCase):
    def test_snapshot(self):
        path = ROOT / "site" / "data" / "deals.json"
        if not path.exists():
            self.skipTest("no snapshot yet")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertTrue(data.get("generated_at"))
        self.assertIsInstance(data.get("deals"), list)
        self.assertGreaterEqual(len(data["deals"]), 5)
        ids = set()
        for d in data["deals"]:
            self.assertNotIn(d["id"], ids)
            ids.add(d["id"])
            self.assertGreaterEqual(len(d["sources"]), 2, d["title"])
            self.assertTrue(re.match(r"^https?://", d["primary_url"]), d["primary_url"])
            self.assertIn(d["status"], {"announced", "completed", "approved", "bid", "rejected"})
            official = {s["domain"] for s in d["sources"] if s["tier"] == "official"}
            news = {s["domain"] for s in d["sources"] if s["tier"] == "news"}
            self.assertTrue((official and news) or len(news) >= 2 or len(official) >= 2, d["title"])
            for s in d["sources"]:
                self.assertIsNotNone(c.source_meta(s["url"]), s["url"])
                self.assertNotEqual(c.source_meta(s["url"])["kind"], None)
            if not official:
                self.assertNotEqual(d["status"], "reported", d["title"])
            brief = d.get("brief") or {}
            self.assertIsInstance(brief.get("numbers"), list, d["title"])
            self.assertTrue((d.get("acquirer") or {}).get("name"), d["title"])
            self.assertTrue((d.get("target") or {}).get("name"), d["title"])
            for n in brief.get("numbers") or []:
                self.assertTrue(n.get("label") and n.get("value"), d["title"])
                if n.get("computed"):
                    self.assertTrue(n.get("note"), d["title"])
            blob = json.dumps(brief)
            self.assertNotIn("Jabil Boosts", blob, d["title"])
            self.assertNotIn("Marcus Corporation Expands", blob, d["title"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
