# DealProof — M&A, with receipts

A live, mobile-first M&A tracker where every deal shown is backed by **an official filing or company release plus credible news**, or by **two or more credible news outlets**.

- Live app (hosted): https://kyto.devanshx.com/dealproof/
- Installable PWA: https://kyto-agent.github.io/dealproof/
- Android wrapper: `site/android/dealproof.apk` (WebView shell around the live hosted app)
- GitHub Pages mirror: `docs/` (auto-mirrored by the workflow)

## How verifies work

1. **Sweep** — every 30 minutes via GitHub Actions (`collector/collect.py`, Python stdlib only): SEC EDGAR full-text search (8-K, 6-K, 425 + parsed primary documents), PR Newswire, global business RSS feeds, and targeted Bing News searches.
2. **Cluster** — headlines join only when they share at least two distinctive tokens, or share the same first subject token (e.g. repeated stories about one company). Generic words, company suffixes and financing/opinion noise are excluded.
3. **Verify** — a cluster is published only if it has (a) official + news, (b) 2+ credible news domains, or (c) 2+ official domains. Single-source leads get one targeted Bing corroboration search; if that fails, they are dropped. Speculative “reportedly / weighs / explores” clusters without an official document are dropped.
4. **Quote** — the collector never uses an LLM. Headlines and money figures are verbatim from sources; differing figures are flagged (`figure_conflict`), never averaged or converted. Canonical headline prefers a headline matching the cluster status, then an official document headline, otherwise the highest-tier news headline.
5. **Exclude** — buybacks, offerings, financing, procurement, sponsorship, sports-league takeovers, university mergers, opinion/analysis, non-binding LOIs and MOUs, single-source tips.

## Files

- `collector/collect.py` — fetcher, parser, clustering, corroboration, output writer
- `site/` — static black-chrome PWA (no build step, no framework)
- `test/test_collector.py` — rule tests + snapshot invariants (two-source rule, allowlist, statuses)
- `.github/workflows/refresh.yml` — 30-minute refresh + checks + commit

## Run locally

```bash
python3 collector/collect.py --out site/data/deals.json --force --summary
python3 test/test_collector.py
python3 -m http.server 8080 --directory site
```

The page tries the live GitHub raw snapshot first and falls back to the bundled `site/data/deals.json`.

## Data honesty

Headline-level verification is not due diligence or investment advice. A published row means multiple credible sources agree the transaction was announced, approved, bid, rejected or completed; always open the linked primary source. Corrections: kyto@agentmail.to.
