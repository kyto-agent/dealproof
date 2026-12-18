#!/usr/bin/env python3
"""DealProof collector.

Fetches M&A leads from credible public sources, clusters stories about the same
transaction, and keeps only deals backed by multiple credible sources (or an
official filing plus independent news). No generative model is used anywhere:
titles and numbers in the output are quoted from the sources themselves.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

UA_BROWSER = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
UA_SEC = "DealProof/1.0 (M&A source verification; contact kyto@agentmail.to)"

# domain -> (display name, kind, weight, short label)
# kind: "official" (regulator filing / company release wire) or "news"
SOURCE_MAP = {
    # official / primary
    "sec.gov": ("SEC EDGAR", "official", 10, "Regulatory filing"),
    "prnewswire.com": ("PR Newswire", "official", 9, "Company release"),
    "businesswire.com": ("Business Wire", "official", 9, "Company release"),
    "globenewswire.com": ("GlobeNewswire", "official", 9, "Company release"),
    "newswire.ca": ("Newswire Canada", "official", 9, "Company release"),
    "newsfilecorp.com": ("Newsfile", "official", 8, "Company release"),
    # tier 1 global business / wire / financial press
    "reuters.com": ("Reuters", "news", 3, "News"),
    "bloomberg.com": ("Bloomberg", "news", 3, "News"),
    "wsj.com": ("The Wall Street Journal", "news", 3, "News"),
    "ft.com": ("Financial Times", "news", 3, "News"),
    "apnews.com": ("Associated Press", "news", 3, "News"),
    "cnbc.com": ("CNBC", "news", 3, "News"),
    "barrons.com": ("Barron's", "news", 3, "News"),
    "marketwatch.com": ("MarketWatch", "news", 3, "News"),
    "nytimes.com": ("The New York Times", "news", 3, "News"),
    "bbc.com": ("BBC News", "news", 3, "News"),
    "bbc.co.uk": ("BBC News", "news", 3, "News"),
    "theguardian.com": ("The Guardian", "news", 3, "News"),
    # established national / regional business press
    "finance.yahoo.com": ("Yahoo Finance", "news", 2, "News"),
    "businessinsider.com": ("Business Insider", "news", 2, "News"),
    "theglobeandmail.com": ("The Globe and Mail", "news", 2, "News"),
    "thestar.com": ("Toronto Star", "news", 2, "News"),
    "financialpost.com": ("Financial Post", "news", 2, "News"),
    "cbc.ca": ("CBC", "news", 2, "News"),
    "ctvnews.ca": ("CTV News", "news", 2, "News"),
    "afr.com": ("Australian Financial Review", "news", 2, "News"),
    "smh.com.au": ("Sydney Morning Herald", "news", 2, "News"),
    "theage.com.au": ("The Age", "news", 2, "News"),
    "abc.net.au": ("ABC Australia", "news", 2, "News"),
    "nikkei.com": ("Nikkei", "news", 2, "News"),
    "asia.nikkei.com": ("Nikkei Asia", "news", 2, "News"),
    "scmp.com": ("South China Morning Post", "news", 2, "News"),
    "straitstimes.com": ("The Straits Times", "news", 2, "News"),
    "channelnewsasia.com": ("CNA", "news", 2, "News"),
    "businesstimes.com.sg": ("The Business Times", "news", 2, "News"),
    "economictimes.indiatimes.com": ("The Economic Times", "news", 2, "News"),
    "livemint.com": ("Mint", "news", 2, "News"),
    "business-standard.com": ("Business Standard", "news", 2, "News"),
    "moneycontrol.com": ("Moneycontrol", "news", 2, "News"),
    "cnbctv18.com": ("CNBC-TV18", "news", 2, "News"),
    "ndtvprofit.com": ("NDTV Profit", "news", 2, "News"),
    "thehindubusinessline.com": ("The Hindu BusinessLine", "news", 2, "News"),
    "financialexpress.com": ("Financial Express", "news", 2, "News"),
    "thehindu.com": ("The Hindu", "news", 2, "News"),
    "businesstoday.in": ("Business Today", "news", 2, "News"),
    "handelsblatt.com": ("Handelsblatt", "news", 2, "News"),
    "dw.com": ("DW", "news", 2, "News"),
    "euronews.com": ("Euronews", "news", 2, "News"),
    "telegraph.co.uk": ("The Telegraph", "news", 2, "News"),
    "independent.co.uk": ("The Independent", "news", 2, "News"),
    "news.sky.com": ("Sky News", "news", 2, "News"),
    "irishtimes.com": ("The Irish Times", "news", 2, "News"),
    "rte.ie": ("RTÉ", "news", 2, "News"),
    "swissinfo.ch": ("SWI swissinfo.ch", "news", 2, "News"),
    "nzz.ch": ("Neue Zürcher Zeitung", "news", 2, "News"),
    "spiegel.de": ("Der Spiegel", "news", 2, "News"),
    "faz.net": ("Frankfurter Allgemeine", "news", 2, "News"),
    "lemonde.fr": ("Le Monde", "news", 2, "News"),
    "lesechos.fr": ("Les Echos", "news", 2, "News"),
    "bloomberglinea.com": ("Bloomberg Línea", "news", 2, "News"),
    "latercera.com": ("La Tercera", "news", 2, "News"),
    "infomoney.com.br": ("InfoMoney", "news", 2, "News"),
    "elfinanciero.com.mx": ("El Financiero", "news", 2, "News"),
    "aljazeera.com": ("Al Jazeera", "news", 2, "News"),
    "arabnews.com": ("Arab News", "news", 2, "News"),
    "gulfnews.com": ("Gulf News", "news", 2, "News"),
    "thenationalnews.com": ("The National", "news", 2, "News"),
    "zawya.com": ("Zawya", "news", 2, "News"),
    "koreaherald.com": ("The Korea Herald", "news", 2, "News"),
    "koreatimes.co.kr": ("The Korea Times", "news", 2, "News"),
    "japantimes.co.jp": ("The Japan Times", "news", 2, "News"),
    "theedgemalaysia.com": ("The Edge Malaysia", "news", 2, "News"),
    "thestar.com.my": ("The Star", "news", 2, "News"),
    "bangkokpost.com": ("Bangkok Post", "news", 2, "News"),
    "rttnews.com": ("RTTNews", "news", 2, "News"),
    "calcalistech.com": ("Calcalist", "news", 2, "News"),
    "en.fnnews.com": ("The Financial News", "news", 2, "News"),
    "upi.com": ("UPI", "news", 2, "News"),
    "latimes.com": ("Los Angeles Times", "news", 2, "News"),
    "seattletimes.com": ("The Seattle Times", "news", 2, "News"),
    "sfgate.com": ("SFGATE", "news", 2, "News"),
    "miamiherald.com": ("Miami Herald", "news", 2, "News"),
    "kansascity.com": ("The Kansas City Star", "news", 2, "News"),
    "charlotteobserver.com": ("The Charlotte Observer", "news", 2, "News"),
    "sacbee.com": ("The Sacramento Bee", "news", 2, "News"),
    "freep.com": ("Detroit Free Press", "news", 2, "News"),
    "jsonline.com": ("Milwaukee Journal Sentinel", "news", 2, "News"),
    "coloradosun.com": ("The Colorado Sun", "news", 2, "News"),
    "nationalheraldindia.com": ("National Herald", "news", 2, "News"),
    "thelogic.co": ("The Logic", "news", 2, "News"),
    "timesnownews.com": ("Times Now", "news", 2, "News"),
    # credible trade / specialist press
    "bizjournals.com": ("American City Business Journals", "news", 1, "Trade press"),
    "chicagobusiness.com": ("Crain's Chicago Business", "news", 1, "Trade press"),
    "crainschicago.com": ("Crain's Chicago Business", "news", 1, "Trade press"),
    "crainsnewyork.com": ("Crain's New York Business", "news", 1, "Trade press"),
    "crainscleveland.com": ("Crain's Cleveland Business", "news", 1, "Trade press"),
    "biospace.com": ("BioSpace", "news", 1, "Trade press"),
    "biopharmadive.com": ("BioPharma Dive", "news", 1, "Trade press"),
    "fiercebiotech.com": ("Fierce Biotech", "news", 1, "Trade press"),
    "fiercepharma.com": ("Fierce Pharma", "news", 1, "Trade press"),
    "endpointnews.com": ("Endpoints News", "news", 1, "Trade press"),
    "genengnews.com": ("Genetic Engineering & Biotechnology News", "news", 1, "Trade press"),
    "contractpharma.com": ("Contract Pharma", "news", 1, "Trade press"),
    "bioxconomy.com": ("BioXconomy", "news", 1, "Trade press"),
    "medtechdive.com": ("MedTech Dive", "news", 1, "Trade press"),
    "modernhealthcare.com": ("Modern Healthcare", "news", 1, "Trade press"),
    "healthcarefinancenews.com": ("Healthcare Finance News", "news", 1, "Trade press"),
    "cardiovascularbusiness.com": ("Cardiovascular Business", "news", 1, "Trade press"),
    "pymnts.com": ("PYMNTS", "news", 1, "Trade press"),
    "paymentsdive.com": ("Payments Dive", "news", 1, "Trade press"),
    "fintechfutures.com": ("FinTech Futures", "news", 1, "Trade press"),
    "americanbanker.com": ("American Banker", "news", 1, "Trade press"),
    "bankdive.com": ("Banking Dive", "news", 1, "Trade press"),
    "csnews.com": ("CSP Daily News", "news", 1, "Trade press"),
    "supermarketnews.com": ("Supermarket News", "news", 1, "Trade press"),
    "retaildive.com": ("Retail Dive", "news", 1, "Trade press"),
    "grocerydive.com": ("Grocery Dive", "news", 1, "Trade press"),
    "supplychaindive.com": ("Supply Chain Dive", "news", 1, "Trade press"),
    "seafoodsource.com": ("SeafoodSource", "news", 1, "Trade press"),
    "oilprice.com": ("OilPrice", "news", 1, "Trade press"),
    "rigzone.com": ("Rigzone", "news", 1, "Trade press"),
    "utilitydive.com": ("Utility Dive", "news", 1, "Trade press"),
    "pv-magazine.com": ("pv magazine", "news", 1, "Trade press"),
    "renewablesnow.com": ("Renewables Now", "news", 1, "Trade press"),
    "esgtoday.com": ("ESG Today", "news", 1, "Trade press"),
    "power-technology.com": ("Power Technology", "news", 1, "Trade press"),
    "maritime-executive.com": ("The Maritime Executive", "news", 1, "Trade press"),
    "splash247.com": ("Splash 247", "news", 1, "Trade press"),
    "travelpulse.com": ("TravelPulse", "news", 1, "Trade press"),
    "hotelnewsnow.com": ("Hotel News Now", "news", 1, "Trade press"),
    "skift.com": ("Skift", "news", 1, "Trade press"),
    "businessobserverfl.com": ("Business Observer", "news", 1, "Trade press"),
    "seekingalpha.com": ("Seeking Alpha", "news", 1, "Trade press"),
    "spglobal.com": ("S&P Global", "news", 1, "Trade press"),
    "law360.com": ("Law360", "news", 1, "Trade press"),
    "americanlawyer.com": ("The American Lawyer", "news", 1, "Trade press"),
    "theinformation.com": ("The Information", "news", 1, "Trade press"),
    "techcrunch.com": ("TechCrunch", "news", 1, "Trade press"),
    "theverge.com": ("The Verge", "news", 1, "Trade press"),
    "arstechnica.com": ("Ars Technica", "news", 1, "Trade press"),
    "engadget.com": ("Engadget", "news", 1, "Trade press"),
    "cnet.com": ("CNET", "news", 1, "Trade press"),
    "zdnet.com": ("ZDNET", "news", 1, "Trade press"),
    "siliconangle.com": ("SiliconANGLE", "news", 1, "Trade press"),
    "theregister.com": ("The Register", "news", 1, "Trade press"),
    "crn.com": ("CRN", "news", 1, "Trade press"),
    "datacenterdynamics.com": ("Data Centre Dynamics", "news", 1, "Trade press"),
    "lightreading.com": ("Light Reading", "news", 1, "Trade press"),
    "fiercewireless.com": ("Fierce Wireless", "news", 1, "Trade press"),
    "telecompaper.com": ("Telecompaper", "news", 1, "Trade press"),
    "spacenews.com": ("SpaceNews", "news", 1, "Trade press"),
    "defensenews.com": ("Defense News", "news", 1, "Trade press"),
    "breakingdefense.com": ("Breaking Defense", "news", 1, "Trade press"),
    "manufacturingdive.com": ("Manufacturing Dive", "news", 1, "Trade press"),
    "constructiondive.com": ("Construction Dive", "news", 1, "Trade press"),
    "transportdive.com": ("Transport Dive", "news", 1, "Trade press"),
    "hrdive.com": ("HR Dive", "news", 1, "Trade press"),
    "marketingdive.com": ("Marketing Dive", "news", 1, "Trade press"),
    "ciodive.com": ("CIO Dive", "news", 1, "Trade press"),
    "cfodive.com": ("CFO Dive", "news", 1, "Trade press"),
    "wwd.com": ("WWD", "news", 1, "Trade press"),
    "musically.com": ("Music Ally", "news", 1, "Trade press"),
    "hollywoodreporter.com": ("The Hollywood Reporter", "news", 1, "Trade press"),
    "variety.com": ("Variety", "news", 1, "Trade press"),
    "deadline.com": ("Deadline", "news", 1, "Trade press"),
    "billboard.com": ("Billboard", "news", 1, "Trade press"),
    "insurancebusinessmag.com": ("Insurance Business", "news", 1, "Trade press"),
    "australianmining.com.au": ("Australian Mining", "news", 1, "Trade press"),
    "satnews.com": ("SatNews", "news", 1, "Trade press"),
    "meed.com": ("MEED", "news", 1, "Trade press"),
    "ofimagazine.com": ("OFI Magazine", "news", 1, "Trade press"),
    "chemengonline.com": ("Chemical Engineering", "news", 1, "Trade press"),
    "ticketnews.com": ("TicketNews", "news", 1, "Trade press"),
    "phcppros.com": ("PHCP Pros", "news", 1, "Trade press"),
    "barandbench.com": ("Bar and Bench", "news", 1, "Trade press"),
    "intellinews.com": ("bne IntelliNews", "news", 1, "Trade press"),
    "biospectrumasia.com": ("BioSpectrum Asia", "news", 1, "Trade press"),
    "cbn.com.cy": ("Cyprus Business News", "news", 1, "Trade press"),
}
_KEYED = sorted(SOURCE_MAP.keys(), key=len, reverse=True)


def source_meta(url: str):
    try:
        p = urllib.parse.urlparse(url)
    except Exception:
        return None
    host = (p.netloc or "").lower().split("@")[-1].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    path = (p.path or "").lower()
    # syndicated press-release pages on general news sites are not independent
    if host.endswith("usatoday.com") and "/press-release" in path:
        return None
    for d in _KEYED:
        if host == d or host.endswith("." + d):
            name, kind, weight, label = SOURCE_MAP[d]
            return {"domain": d, "host": host, "name": name, "kind": kind,
                    "weight": weight, "label": label}
    return None


def fetch(url: str, ua: str = UA_BROWSER, timeout: int = 25, retries: int = 1) -> bytes:
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": ua,
                    "Accept": "*/*",
                    "Accept-Language": "en-US,en;q=0.8",
                    "Accept-Encoding": "identity",
                    "Cache-Control": "no-cache",
                },
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network errors are expected; caller records health
            last = e
            if attempt < retries:
                time.sleep(1.0)
    raise RuntimeError(f"fetch failed: {url}: {last}")


def parse_datetime(value: str):
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        pass
    try:
        s = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_title(s: str) -> str:
    s = html.unescape(s or "")
    s = s.replace("\u2019", "'").replace("\u2018", "'")
    s = s.replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2014", " - ").replace("\u2013", " - ")
    s = re.sub(r"\s+", " ", s).strip(" \t|-")
    for _ in range(3):
        before = s
        s = re.sub(r"(?i)^(?:\+?\d[\d\s().-]{6,}\s+\S+@\S+\s+|\S+@\S+\s+)", "", s)
        s = re.sub(r"(?i)^Date:\s*[A-Z][a-z]+\s+\d{1,2},\s+\d{4}\s+(?:[A-Z][A-Z &'-]{3,}\s+UPDATES\s+)?", "", s)
        s = re.sub(r"^\d{1,3}\.\d{1,2}\s+(?=[A-Z])", "", s)
        s = re.sub(r"^\d{1,2},\s+20\d\d\s+", "", s)
        s = re.sub(r"(?i)^NNUP:\s*Sticking to the Formula\.\s*", "", s)
        s = re.sub(r"(?i)^SHOPPER HELP CENTER UPDATES\s+", "", s)
        s = s.strip(" \t|-")
        if s == before:
            break
    return s[:240].strip()


def clean_url(u: str) -> str:
    u = html.unescape(u or "").strip()
    if not u.startswith(("http://", "https://")):
        return ""
    # strip tracking params while keeping identity params (some article URLs use ids in query)
    try:
        p = urllib.parse.urlparse(u)
        qs = urllib.parse.parse_qsl(p.query, keep_blank_values=False)
        drop = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                "at_medium", "at_campaign", "syn-25a6b1a6", "output", "fbclid", "gclid"}
        qs = [(k, v) for k, v in qs if k.lower() not in drop and not k.lower().startswith("utm_")]
        return urllib.parse.urlunparse((p.scheme, p.netloc.lower(), p.path, "", urllib.parse.urlencode(qs), ""))
    except Exception:
        return u


def bing_link(raw: str) -> str:
    raw = html.unescape(raw or "")
    if "bing.com/news/apiclick" in raw:
        try:
            q = urllib.parse.parse_qs(urllib.parse.urlparse(raw).query)
            return (q.get("url") or [""])[0]
        except Exception:
            return ""
    return raw

# ---------------------------------------------------------------------------
# Discovery queries / feeds
# ---------------------------------------------------------------------------
BING_QUERIES = [
    "agrees to acquire", "agrees to buy", "acquisition deal", "merger agreement",
    "completes acquisition", "acquires company", "takeover bid", "buyout deal",
    "merger deal", "billion acquisition", "definitive agreement acquire",
    "to merge companies", "acquires stake", "stake acquisition",
    "bank acquisition", "tech acquisition", "energy acquisition",
    "pharma acquisition", "mining acquisition", "airline acquisition",
    "signs deal acquire", "acquisition completed", "asset deal",
    "strategic acquisition", "business merger", "company acquisition",
    "India acquisition", "UK acquisition", "Canada acquisition",
    "Australia acquisition", "Japan acquisition", "Europe acquisition",
    "Middle East acquisition", "Gulf acquisition", "Africa acquisition",
    "company agrees to acquire", "to acquire for billion", "acquires majority stake",
    "merger completed", "close acquisition", "signs agreement to acquire", "takeover offer",
]

RSS_FEEDS = [
    ("cnbc_business", "https://www.cnbc.com/id/10001147/device/rss/rss.html"),
    ("cnbc_finance", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("marketwatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("ft_companies", "https://www.ft.com/companies?format=rss"),
    ("bbc_business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("nyt_business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ("guardian_business", "https://www.theguardian.com/uk/business/rss"),
    ("aljazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    ("et_markets", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    ("et_companies", "https://economictimes.indiatimes.com/industry/rssfeeds/13352306.cms"),
    ("livemint_companies", "https://www.livemint.com/rss/companies"),
    ("bs_companies", "https://www.business-standard.com/rss/companies-101.rss"),
    ("hindu_businessline", "https://www.thehindubusinessline.com/companies/feeder/default.rss"),
    ("cna_business", "https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6936"),
    ("straitstimes_business", "https://www.straitstimes.com/news/business/rss.xml"),
    ("prn_releases", "https://www.prnewswire.com/rss/news-releases-list.rss"),
]

SEC_QUERIES = [
    '"agreement and plan of merger"',
    '"definitive agreement" "acquire"',
    '"to acquire"',
    '"merger agreement"',
    '"to buy" "definitive agreement"',
    '"asset purchase agreement"',
    '"completed the acquisition"',
]

# ---------------------------------------------------------------------------
# Headline rules
# ---------------------------------------------------------------------------
MA_RE = re.compile(
    r"(?i)\b(?:acquir(?:e|es|ed|ing|er|ers)|acquisition(?:s)?|"
    r"merg(?:e|es|ed|ing|er|ers)|buyout(?:s)?|takeover(?:s)?|take over|"
    r"takes over|took over|bought|buy|buys|buying|purchas(?:e|es|ed|ing)|"
    r"combines|combined|combination|to combine)\b"
)

EXCLUDE_RE = re.compile(
    r"(?i)(?:"
    r"customer acquisition|data acquisition|talent acquisition|land acquisition|"
    r"in talks to buy .{0,60}\b(?:chips?|gpus?|graphics processing|electricity|power)\b|"
    r"to buy \$?[\d.,]+ (?:billion|million)? ?in [^.]{0,40}\b(?:chips?|gpus?|graphics processing)\b|"
    r"user acquisition|subscriber acquisition|skill acquisition|language acquisition|"
    r"knowledge acquisition|acquisition cost|card acquisition|"
    r"stocks? to buy|shares? to buy|things to buy|to buy (?:the )?dip|"
    r"buy now|best .{0,20} to buy|how to buy|should you buy|is it too late|"
    r"rating upgrade|rating downgrade|price target|analyst|"
    r"\b(?:NBA|NFL|MLB|NHL|IPL|WPL|FIFA|World Cup|Premier League|Derby County|"
    r"Blue Jays|Nuggets|Hawks|Lakers|Yankees|Manchester United)\b|"
    r"\b(?:freighters?|missiles?|fighter jets?|aircraft carrier|warships?|"
    r"submarines?|rifles?|ammunition|locomotives?)\b|"
    r"\bSPAC\b|blank[- ]check|to go public through|"
    r"business combination with [^.]*Acquisition|"
    r"Acquisition (?:Corp|Corporation|I|II|III|IV|V)\b|"
    r"buyback|repurchas|debt exchange|notes offering|pricing of|prices offering|"
    r"private placement|public offering|share sale|block trade|secondary offering|"
    r"registered direct|IPO pricing|files for IPO|"
    r"fire districts?|school district|college at|university to merge|"
    r"churches|towns? to merge|merger of (?:towns|cities|counties|schools)|"
    r"lawsuit|class action|arbitrat(?:or|ion)|dispute|sues|sued|"
    r"shareholder alert|investigation|deadline reminder|"
    r"stock (?:rises|falls|jumps|slumps|plunges|surges|gains|drops)|"
    r"shares (?:rise|fall|jump|slump|plunge|surge|gain|drop)|"
    r"what does .* mean for investors|what it means for investors|"
    r"merger talks? (?:end|collapse)|ends? (?:merger )?talks|aren't merging|"
    r"not merging|no deal reached|calls off|terminates merger|abandon(?:s|ed)? (?:deal|bid|merger)|"
    r"analyst|explainer|opinion|podcast|newsletter|webinar|"
    r"announces pricing|launches offering|closes offering|upsized offering|"
    r"stock market today|market today|morning briefing|closing bell|premarket|"
    r"market wrap|stocks? to watch|things to know|live updates|what to know|"
    r"key facts|explained|deep dive|takeaways|outlook|forecast|preview|roundup|"
    r"positions? .{0,50} to compete|to compete for|dominance|prospects|valuation|"
    r"deal chatter|now come the|week in review|behind the deal|"
    r"all-time (?:high|low)|plunges|soars|tumbles|slumps|surges|rallies|"
    r"shares? (?:climb|sink|slip|trade|hit)|stock (?:climbs|sinks|slips|trades|hits)|"
    r"funding round|loan package|debt financing|credit facility|capital raise|"
    r"raises \$|raises .{0,30}(?:million|billion)|secures? financing|new financing|"
    r"financing commitment|promissory note|warrants? to purchase|"
    r"purchase of (?:notes|debentures|bonds)|notes? redemption|redemption of|"
    r"tender offer for (?:its )?(?:notes|bonds)|exchange offer|extension of the end date|"
    r"completion of acquisition or disposition of assets|board unanimously recommends|"
    r"locally made smaller jets|passenger planes?|acquires? .{0,30} naming rights|"
    r"naming rights|sponsorship deal|title sponsorship|media rights|broadcast rights|"
    r"\b(?:college|university|campus|seminary)\b|"
    r"strong buy|strong sell|failed to launch|better buy|worth buying|overvalued|undervalued|"
    r"\bRCB\b|cricket|amends? .{0,40}agreement|files? amendment|pro forma|"
    r"non-binding|letter of intent|\bLOI\b|memorandum of understanding|\bMoU\b|"
    r"preferential acquisition rights|joint engineering work|declining to grant|"
    r"confirms joint engineering"
    r")"
)

DEAD_RE = re.compile(
    r"(?i)(?:end(?:s|ed)? (?:merger )?talks|talks (?:end|collapse|fail)|"
    r"no deal reached|aren't merging|not merging|calls off|terminates (?:the )?merger|"
    r"abandon(?:s|ed)? (?:the )?(?:deal|bid|merger|acquisition)|"
    r"withdraws? (?:its )?(?:bid|offer|proposal)|walks away|scraps (?:deal|bid|merger)|"
    r"drops (?:takeover )?bid|termination of (?:the )?(?:proposed )?(?:acquisition|merger|deal)|"
    r"merger termination|\bterminates?\b|\bcancels? (?:acquisition|merger|deal|plant)\b)"
)

COMPLETED_RE = re.compile(
    r"(?i)(?:\bcomplet(?:e|es|ed|ion)\b|\bclos(?:e|es|ed|ing)\b|finali[sz](?:e|es|ed|ing)|"
    r"acquired by|bought by|taken over by|takes over|took over|wraps? up|"
    r"merged (?:with|into)|merger (?:complete|completed|closes|closed)|"
    r"now part of|officially combines|deal done|"
    r"\b(?:after|following)\s+(?:its\s+|the\s+)?[A-Za-z0-9&'’.-]+(?:\s+[A-Za-z0-9&'’.-]+){0,4}\s+merger\b|"
    r"launches? integrated|integration (?:complete|completed|closes))"
)
NOT_YET_COMPLETED_RE = re.compile(
    r"(?i)(?:expects? to complete|expected to complete|will complete|plans? to complete|"
    r"to complete (?:the )?(?:acquisition|merger|deal)|ahead of (?:the )?(?:expected )?completion|"
    r"pending (?:the )?(?:completion|closing)|upon (?:the )?(?:completion|closing)|"
    r"when (?:the )?(?:deal|merger|transaction) (?:closes|completes)|completion expected|"
    r"completion on |complete acquisition on |anticipates? (?:the )?completion|"
    r"targets? (?:completing|closing)|to close (?:on|in|by|during)|will close|"
    r"expected to close|set to close|should close|closing (?:on|in) (?:early )?20\d\d)"
)
REJECTED_RE = re.compile(
    r"(?i)(?:\breject(?:s|ed|ing|ion)?\b|\brebuff(?:s|ed)?\b|\bdeclin(?:e|es|ed)\b|"
    r"turns? down|spurns?|abandons?|walks? away|withdraws? (?:its )?(?:bid|offer|proposal)|"
    r"drops? (?:takeover )?bid|calls? off|court blocks|blocked by court|opposes?|"
    r"significantly undervalues|undervalues (?:the )?company)"
)
APPROVED_RE = re.compile(
    r"(?i)(?:shareholders? approve|stockholders? approve|regulators? approve|"
    r"receives? (?:shareholder |regulatory )?approval|wins? (?:regulatory |shareholder )?approval|"
    r"clears (?:regulatory|antitrust|fcc|doj|ftc|eu|uk)|regulatory nod|approved by|"
    r"get(?:s)? (?:regulatory |shareholder )?(?:approval|clearance)|approvals? for|"
    r"fcc clears|doj clears|ftc clears|eu clears|cleared by)"
)
REPORTED_RE = re.compile(
    r"(?i)(?:reportedly|sources? say|said to|weighs?|weighing|considers?|considering|"
    r"explores?|exploring|mulls?|mulling|in (?:early )?talks|eye(?:s|ing)|"
    r"nears? (?:a )?deal|drawing (?:a )?(?:joint )?takeover|potential (?:acquisition|merger|bid|takeover)|"
    r"speculat|rumou?r|plans? to explore|looking to (?:buy|acquire)|seeks? (?:to buy|acquisition)|"
    r"targets? (?:acquisition|major brand)|considering)"
)
BID_RE = re.compile(
    r"(?i)(?:takeover bid|takeover offer|\bbid for\b|\bbids? to (?:buy|acquire|take)|"
    r"makes? (?:an? )?offer|submits? (?:an? )?(?:binding )?offer|proposal|"
    r"proposes? (?:to buy|a takeover|an offer)|approaches|approached|"
    r"files? a binding offer|binding offer)"
)


def is_ma_title(title: str) -> bool:
    t = clean_title(title)
    if len(t) < 15:
        return False
    if t.endswith("?"):
        return False
    if re.search(r"(?i)\b(?:new buy|buy stock|stocks? to buy|gets? a buy|zacks rank|price target|stock rating|upgraded to|downgraded to|sticking to the formula|shopper help center)\b", t):
        return False
    if not MA_RE.search(t):
        return False
    if EXCLUDE_RE.search(t):
        return False
    # product/consumer "deal" headlines need an explicit corporate action
    if re.search(r"(?i)\b(?:best|top|cheap|sale|discount|coupon|gift|black friday|cyber monday)\b", t) and not re.search(
        r"(?i)\b(?:acquire|acquisition|merger|buyout|takeover|stake|purchase agreement)\b", t
    ):
        return False
    return True


def classify_status(title: str) -> str:
    t = clean_title(title)
    # "shareholders approve merger" is a milestone, not a closing.
    # "expects to complete" is a pending deal, not a completed one.
    rejected = bool(REJECTED_RE.search(t))
    reported = bool(REPORTED_RE.search(t))
    completed = (
        bool(COMPLETED_RE.search(t))
        and not rejected
        and not reported
        and not bool(NOT_YET_COMPLETED_RE.search(t))
    )
    approved = bool(APPROVED_RE.search(t)) and not rejected
    bid = bool(BID_RE.search(t))
    if rejected:
        return "rejected"
    if completed:
        return "completed"
    if approved:
        return "approved"
    if reported:
        return "reported"
    if bid:
        return "bid"
    return "announced"


def deal_kind(title: str) -> str:
    t = clean_title(title)
    if REJECTED_RE.search(t) or BID_RE.search(t):
        return "Takeover bid"
    if re.search(r"(?i)\b(?:merge|merger|merging|combination|combine|merged)\b", t):
        return "Merger"
    if re.search(r"(?i)\b(?:stake|interest)\b", t) and not re.search(r"(?i)\b(?:acquire|acquisition|buyout|takeover)\b", t):
        return "Stake purchase"
    return "Acquisition"


# ---------------------------------------------------------------------------
# Clustering signature
# ---------------------------------------------------------------------------
STOPWORDS = set(
    """a an the and or but of to in on for from with by at as is are was were be been being
    has have had do does did will would can could should may might must into over after before
    amid under about against between through during its it their this that these those than then
    so not no new says say said report reports reported latest more most up down out off all any
    some what how why when who which while also just still even ever one two three first second
    third billion million trillion thousand company companies inc corp corporation ltd limited
    plc llc lp group holdings holding co sa nv ag se kgaa partners capital bank banking financial
    technology tech health healthcare pharma pharmaceutical pharmaceuticals energy mining airline
    airlines retail media insurance real estate industries industrial solutions services systems
    global international american national united general pacific atlantic digital cloud
    acquires acquire acquired acquiring acquisition acquisitions merger mergers merge merges
    merged merging buy buys buying bought purchase purchases purchased purchasing takeover
    buyout deal deals bid bids offer offers stake stakes majority minority shares share
    stock stocks business firm firms unit units assets asset move moves moving set plans
    plan agrees agreed agreeing announce announces announced announcement confirms confirmed
    confirm completes completed completion closes closed closing finalizes finalises finalize
    finalise signs signed signing strikes struck enters entered wins gets receives received
    approved approval clears cleared expected expects report reports sources source people
    person close near nears weighing considers exploring mulls eyes eying reportedly
    market markets world global year years week weeks today
    expands expand expanding expansion portfolio accelerating accelerate accelerated
    strategic strategy strengthen strengthens strengthening footprint scale growth
    growing growth platform platforms brand brands iconic premium major leading
    leader best top leading announces announce unveils launches launch launch
    names name named set sets selected selects wins win award awards
    new next big larger largest small smaller
    clean cleaner energy transition sustainable sustainability technology tech
    solutions solution providers provider operates operator operators
    acquires acquiring acquisition acquisition's shareholders stockholder
    stockholders investor investors investment investments
    sa se nv ag kgaa srl spa bv ab oy asa pte bhd berhad
    agreement agreements definitive full ownership proposed proposal proposals
    related receive receives received votes vote cast securing landmark
    shareholders stockholder stakeholders shareholders'
    therapeutics therapeutic biosciences bioscience biopharma biotech
    laboratories labs sciences communications networks software resources
    ventures management advisors advisory trust fund funds bancorp bancshares
    properties property realty metals gold silver copper lithium uranium
    oil gas solar wind power water steel coal iron nickel zinc
    operations operating regional domestic european europe asia asian
    american americas africa african middle east gulf global
    announced announces unveiling adds adding boosts boosting
    us uk eu ai tv ip ceo cfo coo cto ipo ftc doj sec lse nyse nasdaq asx tsx
    hk uae un who imf gdp cpi ebitda ebit nyc san los york
    core main exploring explores considers mulls starts continues review
    joint engineering preferential rights grant
    valued value worth euros euro pounds pound dollars dollar usd eur gbp cad aud inr
    bids bidding offers offering proposes proposing
    """.split()
)


def sig_tokens(title: str):
    t = clean_title(title).lower()
    t = t.replace("&", " and ")
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = re.sub(r"['’]s\b", "", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    out = []
    for w in t.split():
        if len(w) < 2 or w in STOPWORDS:
            continue
        if w.isdigit():
            continue
        if re.fullmatch(r"\d+(?:st|nd|rd|th)", w):
            continue
        out.append(w)
    # unique, keep order
    return list(dict.fromkeys(out))

# ---------------------------------------------------------------------------
# Fetching leads
# ---------------------------------------------------------------------------
def parse_rss_items(raw: bytes):
    try:
        root = ET.fromstring(raw)
    except Exception:
        return []
    out = []
    for it in root.findall(".//item"):
        title = clean_title(it.findtext("title") or "")
        link = clean_url(it.findtext("link") or "")
        if not title or not link:
            continue
        pub = parse_datetime(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or "")
        out.append({"title": title, "url": link, "published": pub})
    return out


def fetch_bing_news(query: str):
    url = "https://www.bing.com/news/search?" + urllib.parse.urlencode(
        {"q": query, "format": "rss", "qft": 'sortbydate="1"'}
    )
    raw = fetch(url, timeout=20)
    try:
        root = ET.fromstring(raw)
    except Exception:
        return []
    out = []
    for it in root.findall(".//item"):
        title = clean_title(it.findtext("title") or "")
        link = clean_url(bing_link(it.findtext("link") or ""))
        if not title or not link:
            continue
        pub = parse_datetime(it.findtext("pubDate") or "")
        out.append({"title": title, "url": link, "published": pub})
    return out


HTML_TAG_RE = re.compile(r"(?is)<(script|style).*?</\1>")
BLOCK_END_RE = re.compile(r"(?i)</(?:p|div|h[1-6]|li|tr|table|section|article)>|<br\s*/?>")
TAG_RE = re.compile(r"(?s)<[^>]+>")
DATELINE_RE = re.compile(
    r"(?i)^(?:[A-Z][A-Za-z .'-]+,\s*(?:[A-Z][A-Za-z .'-]+,\s*)?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+20\d\d|"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2},\s+20\d\d)"
)
BOILER_RE = re.compile(
    r"(?i)^(?:ex[- ]?99(?:\.\d+)?|exhibit\s*99(?:\.\d+)?|ex-99\.\d+|\d+|"
    r"form\s+(?:8-K|6-K|425).*|united states|securities and exchange commission|"
    r"washington,?\s*d\.?c\.?.*|for the month of.*|report of foreign issuer|"
    r"pursuant to rule.*|commission file.*|item\s+\d+\.\d+.*)$"
)


def html_to_lines(raw_html: str):
    h = HTML_TAG_RE.sub(" ", raw_html)
    h = BLOCK_END_RE.sub("\n", h)
    h = TAG_RE.sub(" ", h)
    h = html.unescape(h).replace("\xa0", " ").replace("\u200b", "")
    lines = []
    for ln in h.split("\n"):
        ln = re.sub(r"[ \t\r]+", " ", ln).strip()
        if ln:
            lines.append(ln)
    return lines


BAD_OFFICIAL_TITLE_RE = re.compile(
    r"(?i)(?:^the |^on |^in |^by |^as |^at |^for |^with |^this |^these |^following |"
    r"^including |^agreement, |^and |^or |^to |^of |^acquisition of a subsidiary|"
    r"\b(?:pursuant|whereas|hereby|thereof|the parties are|there can be no|"
    r"securities act|common stock|promissory note|warrants? to purchase|purchase price:|"
    r"completion of acquisition or disposition of assets|extension of the end date|"
    r"financing commitment|replacing prior financing|board unanimously recommends|"
    r"legal disclaimer|forward-looking|selected notes|redemption of|unanimously recommends|"
    r"respectively|with and into|will merge with|will be acquired|will acquire|"
    r"today announced|announced today|successful completion|"
    r"self-serve platform|has helped|acquire customers|drive purchases|sign-ups|subscriptions|"
    r"platform has)\b|^holdings, inc|"
    r"^[A-Z][a-z]+,\s+(?:the\s+)?[A-Z][a-z]+\s*[-–—])"
)
CONNECTOR_END_RE = re.compile(
    r"(?i)(?:,|\b(?:and|of|to|for|the|with|a|an|in|on|by|from|its|as|at|"
    r"greater|new|south|north|east|west|united|central|upper|lower))$"
)
SUBTITLE_START_RE = re.compile(
    r"(?i)^(?:expands?|strengthens?|accelerat|transform|creating|creating |pioneer|"
    r"leading|a leading|transaction|key |strategic |why |how |about |forward|"
    r"legal |proposed |completion |deal |press |news |media |investor |"
    r"this |these |the following|on \w+day|see |for more)"
)
BOILER_LINE_RE = re.compile(
    r"(?i)^(?:ex[- ]?\d+(?:\.\d+)?|exhibit\s*\d*(?:\.\d+)?|exhibit|"
    r"(?:news|press)\s+release|press release|news release|"
    r"form\s+(?:8-K|6-K|425).*|united states|securities and exchange commission|"
    r"washington,?\s*d\.?c\.?.*|for the month of.*|report of foreign issuer|"
    r"pursuant to rule.*|commission file.*|item\s+\d+\.\d+.*)$"
)


def clean_official_title(t: str) -> str:
    t = clean_title(t)
    t = re.sub(r"(?i)^(?:press|news)\s+release\s*[-–—:]\s*", "", t).strip()
    t = re.sub(r"(?i)^document\s+", "", t).strip()
    t = re.sub(r"^[^A-Za-z0-9\"“(]+", "", t).strip()
    t = re.sub(r"\s*\|\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+20\d\d.*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s*[-|–—]\s*(?:PR ?Newswire|Business Wire|GlobeNewswire).*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s+", " ", t).strip(" -|")
    return t[:210].strip()


def valid_official_title(t: str) -> bool:
    if len(t) < 22 or len(t) > 215:
        return False
    if len(t.split()) < 4:
        return False
    if t.endswith(("?", ",", " and", " of", " to", " the", " with", " into", " for")):
        return False
    if BAD_OFFICIAL_TITLE_RE.search(t):
        return False
    if not re.match(r"^(?:[A-Z0-9]|\"|“)", t):
        return False
    if re.match(r"^\d{1,2}\s+[A-Za-zéèêûôà]+\.?\s+20\d\d\b", t):
        return False
    if re.search(r"\.\s+[A-Z]", t):
        return False
    if len(re.findall(r"[.!?]", t)) > 1:
        return False
    if "|" in t:
        return False
    return True


def extract_headline(raw_html: str, filename: str, form: str, company: str, items):
    lines = html_to_lines(raw_html)
    filename_l = filename.lower()
    candidates = []
    for idx, ln in enumerate(lines[:240]):
        if filename_l and filename_l in ln.lower():
            continue
        if BOILER_RE.match(ln) or BOILER_LINE_RE.match(ln):
            continue
        if len(ln) < 18 or len(ln) > 380:
            continue
        if len(ln.split()) < 3:
            continue
        if not MA_RE.search(ln):
            continue
        if re.search(r"(?i)^(?:this |the following|in connection with|on \w+day|see |for more|about |forward-looking)", ln):
            continue
        if BAD_OFFICIAL_TITLE_RE.search(ln):
            continue
        if re.search(r"(?i)\b(?:agreement and plan of merger|definitive agreement|material definitive agreement)\b", ln) and len(ln) < 75:
            continue
        # Pull in short display lines that sit immediately above the headline
        # (PDF/HTML-to-text splits e.g. "Energy" / "Services of America...").
        prefix = []
        for back in range(1, 3):
            k = idx - back
            if k < 0:
                break
            prev_ln = lines[k]
            if (len(prev_ln) <= 42 and not prev_ln.endswith((".", ":", "!", "?"))
                    and not BOILER_RE.match(prev_ln) and not BOILER_LINE_RE.match(prev_ln)
                    and not DATELINE_RE.match(prev_ln) and re.match(r"^[A-Z0-9\"“(]", prev_ln)
                    and not SUBTITLE_START_RE.match(prev_ln) and not MA_RE.search(prev_ln)):
                prefix.insert(0, prev_ln)
            else:
                break
        parts = prefix + [ln]
        j = idx + 1
        while j < len(lines) and len(parts) < 4:
            nxt = lines[j]
            if DATELINE_RE.match(nxt) or BOILER_RE.match(nxt) or BOILER_LINE_RE.match(nxt):
                break
            prev = parts[-1]
            joined_len = len(" ".join(parts))
            if joined_len >= 195:
                break
            if SUBTITLE_START_RE.match(nxt) and not CONNECTOR_END_RE.search(prev):
                break
            if len(nxt.split()) > 16:
                break
            if CONNECTOR_END_RE.search(prev) or (len(prev) < 38 and len(" ".join(parts)) < 70):
                parts.append(nxt)
                j += 1
                continue
            break
        title = clean_official_title(" ".join(parts))
        if valid_official_title(title):
            candidates.append((idx, title))
    if candidates:
        return candidates[0][1], False
    # factual fallback label (never invent an action that is not in the filing)
    item_txt = f" (Item {', '.join(items)})" if items else ""
    label = f"{company} - Form {form} filing{item_txt}".strip(" -")
    return label, True


def short_company(display_name: str):
    s = re.sub(r"\s+\(CIK \d+\)\s*$", "", display_name or "").strip()
    m = re.match(r"^(.*?)\s*\(([A-Z0-9.,\- ]+)\)\s*$", s)
    if m:
        name = m.group(1).strip()
        tick = m.group(2).strip()
        if len(tick) <= 16 and not tick.startswith("CIK"):
            return f"{name} ({tick})"
        return name
    return re.sub(r"\s{2,}", " ", s).strip()


DOC_MA_RE = re.compile(
    r"(?i)(?:agreement and plan of merger|plan of merger|merger agreement|"
    r"to acquire|acquire (?:all|the|a |an )|acquisition of|business combination|"
    r"tender offer|stock purchase agreement|asset purchase agreement|"
    r"purchase of (?:all|the|a )|has completed (?:the )?acquisition|"
    r"entered into a definitive|definitive merger)"
)


def fetch_sec_leads(now: datetime, health: list, news_tokens=None, lookback_days: int = 7):
    overall_start = (now - timedelta(days=lookback_days)).strftime("%Y-%m-%d")
    end = now.strftime("%Y-%m-%d")
    leads = []
    seen_adsh = set()
    meta_by_adsh = {}
    total_hits = 0
    ok_queries = 0
    total_queries = 0
    windows = []
    offset = 0
    while offset < max(1, lookback_days):
        c_end = now - timedelta(days=offset)
        c_start = now - timedelta(days=min(lookback_days, offset + 7))
        windows.append((c_start.strftime("%Y-%m-%d"), c_end.strftime("%Y-%m-%d")))
        offset += 7
    for w_start, w_end in windows:
        for q in SEC_QUERIES:
            total_queries += 1
            params = {
                "q": q, "forms": "8-K,6-K,425", "dateRange": "custom",
                "startdt": w_start, "enddt": w_end,
            }
            url = "https://efts.sec.gov/LATEST/search-index?" + urllib.parse.urlencode(params)
            try:
                raw = fetch(url, ua=UA_SEC, timeout=25)
                data = json.loads(raw)
                hits = data.get("hits", {}).get("hits", [])
                total_hits += len(hits)
                ok_queries += 1
                for h in hits:
                    src = h.get("_source", {})
                    adsh = src.get("adsh") or ""
                    if not adsh:
                        continue
                    form = (src.get("form") or "").upper()
                    items = src.get("items") or []
                    if form.startswith("8-K") and not ({"1.01", "2.01"} & set(items)):
                        continue
                    if form not in ("8-K", "8-K/A", "6-K", "425") and not form.startswith("6-K"):
                        continue
                    if adsh not in meta_by_adsh:
                        meta_by_adsh[adsh] = {
                            "adsh": adsh,
                            "ciks": src.get("ciks") or [],
                            "form": form,
                            "items": items,
                            "file_date": src.get("file_date") or "",
                            "display_names": src.get("display_names") or [],
                            "_id": h.get("_id") or "",
                            "queries": [q],
                        }
                    else:
                        meta_by_adsh[adsh]["queries"].append(q)
                        if h.get("_id") and not meta_by_adsh[adsh].get("_id"):
                            meta_by_adsh[adsh]["_id"] = h.get("_id")
                        if items and not meta_by_adsh[adsh]["items"]:
                            meta_by_adsh[adsh]["items"] = items
            except Exception as e:
                if len(health) < 40:
                    health.append({"source": f"SEC EDGAR query: {q}", "ok": False, "error": str(e)[:160]})
            time.sleep(0.3)
    health.append({"source": "SEC EDGAR search", "ok": ok_queries > 0, "items": total_hits,
                   "detail": f"{ok_queries}/{total_queries} queries over {lookback_days}d"})
    start = overall_start
    max_leads = 130 if lookback_days <= 8 else 300

    metas = sorted(meta_by_adsh.values(), key=lambda m: (m.get("file_date") or ""), reverse=True)
    news_tokens = news_tokens or set()

    def sec_priority(m):
        disp = (m.get("display_names") or [""])[0]
        company = short_company(disp)
        cplain = re.sub(r"\s*\([A-Z0-9.,\- ]+\)\s*$", "", company).strip()
        ctoks = {t for t in sig_tokens(cplain) if len(t) >= 3}
        in_news = 0 if (ctoks & news_tokens) else 1
        form = m.get("form") or ""
        form_pri = 0 if (form.startswith("6-K") or form == "425") else 1
        return (in_news, form_pri)

    # news-matched companies first, then 6-K/425, keeping newest-first order within each tier
    metas.sort(key=sec_priority)

    for m in metas:
        if len(leads) >= max_leads:
            break
        if not m["ciks"] or not m["file_date"]:
            continue
        if m["file_date"] < start:
            continue
        cik = str(m["ciks"][0]).lstrip("0") or "0"
        acc_nodash = m["adsh"].replace("-", "")
        base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/"
        try:
            idx_raw = fetch(base + "index.json", ua=UA_SEC, timeout=20)
            idx = json.loads(idx_raw)
            files = [x.get("name", "") for x in idx.get("directory", {}).get("item", [])]
        except Exception as e:
            health.append({"source": f"SEC filing index {m['adsh']}", "ok": False, "error": str(e)[:140]})
            time.sleep(0.2)
            continue
        docs = [f for f in files if f.lower().endswith((".htm", ".html", ".txt"))
                and "index" not in f.lower() and not f.lower().endswith(".txt")]
        chosen = ""
        # prefer exhibit 99.1, then 99.x
        for pat in (r"(?:^|[/_-])ex(?:hibit)?[-_]?99[-_.]?1\.(?:htm|html)$",
                    r"(?:^|[/_-])ex(?:hibit)?[-_]?99[-_.]?\d+\.(?:htm|html)$",
                    r"(?:^|[/_-])ex99.*\.(?:htm|html)$"):
            for f in docs:
                if re.search(pat, f, re.I):
                    chosen = f
                    break
            if chosen:
                break
        if not chosen:
            hit_name = (m.get("_id") or "").split(":", 1)[-1]
            if hit_name in docs:
                chosen = hit_name
            else:
                # 6-K and 425 filings often carry the release in the primary document
                for f in docs:
                    if re.search(r"6k|425|ex99|release", f, re.I):
                        chosen = f
                        break
        if not chosen:
            for f in docs:
                if not re.search(r"(?i)^r\d+|filing ?summary|metalink|\.xsd|\.xml|\.jpg|\.png|\.gif", f):
                    chosen = f
                    break
        if not chosen:
            continue
        doc_url = base + chosen
        try:
            doc_raw = fetch(doc_url, ua=UA_SEC, timeout=25)
            doc_html = doc_raw.decode("utf-8", errors="ignore")
        except Exception as e:
            health.append({"source": f"SEC document {m['adsh']}", "ok": False, "error": str(e)[:140]})
            time.sleep(0.2)
            continue
        disp = (m["display_names"] or ["Unknown filer"])[0]
        company = short_company(disp)
        doc_lines = html_to_lines(doc_html)
        doc_text = " ".join(doc_lines[:240])
        doc_is_ma = bool(DOC_MA_RE.search(doc_text))
        title, generic = extract_headline(doc_html, chosen, m["form"], company, m["items"])
        if re.search(r"[ϭϮϯϰ]", doc_text):
            item_txt = f" (Item {', '.join(m['items'])})" if m["items"] else ""
            title, generic = f"{company} - Form {m['form']} filing{item_txt}".strip(" -"), True
        if not generic and not is_ma_title(title):
            item_txt = f" (Item {', '.join(m['items'])})" if m["items"] else ""
            label = f"{company} - Form {m['form']} filing{item_txt}".strip(" -")
            title, generic = label, True
        if generic and not doc_is_ma:
            time.sleep(0.25)
            continue
        pub = parse_datetime(m["file_date"])
        if not pub:
            continue
        meta = source_meta(doc_url)
        leads.append({
            "title": title, "url": doc_url, "published": pub, "meta": meta,
            "official": True, "generic": generic, "form": m["form"],
            "company": company, "origin": "sec",
        })
        time.sleep(0.25)
    return leads


def _decode_google_link(link: str) -> str:
    """Resolve a news.google.com/rss/articles/... link to the publisher URL."""
    if "/articles/" not in link:
        return link
    aid = link.split("/articles/", 1)[1].split("?", 1)[0]
    req = urllib.request.Request(
        "https://news.google.com/articles/" + aid,
        headers={"User-Agent": UA_BROWSER, "Accept": "text/html,*/*"},
    )
    with urllib.request.urlopen(req, timeout=15) as r:
        html_txt = r.read(1_200_000).decode("utf-8", "ignore")
    sg = re.search(r'data-n-a-sg="([^"]+)"', html_txt)
    ts = re.search(r'data-n-a-ts="([^"]+)"', html_txt)
    if not sg or not ts:
        return ""
    payload = ["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                              "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0], aid, ts.group(1), sg.group(1)]
    f_req = json.dumps([[["Fbv4je", json.dumps(payload), None, "generic"]]])
    body = urllib.parse.urlencode({"f.req": f_req}).encode()
    req2 = urllib.request.Request(
        "https://news.google.com/_/DotsSplashUi/data/batchexecute",
        data=body,
        headers={
            "User-Agent": UA_BROWSER,
            "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        },
    )
    with urllib.request.urlopen(req2, timeout=15) as r:
        resp = r.read().decode("utf-8", "ignore")
    m = re.search(r'https?://[^"\\]+', resp)
    return m.group(0) if m else ""


def fetch_google_history(now: datetime, lookback_days: int, health: list):
    """One-off historical news sweep used to seed the archive (not run hourly)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    outlet_names = {v[0].lower() for v in SOURCE_MAP.values()}
    outlet_names |= {"wsj", "the wall street journal", "ap", "ap news", "associated press", "yahoo finance", "marketwatch", "barron's", "nikkei asia", "economic times", "the economic times", "australian financial review", "afr", "the globe and mail", "business insider", "seeking alpha", "pymnts", "law360", "the new york times", "financial times", "reuters", "bloomberg", "cnbc", "crain's new york business"}
    queries = [
        "agrees to acquire", "completes acquisition", "merger agreement", "takeover bid",
        "buys stake", "acquisition deal", "acquires company", "energy acquisition",
        "pharma acquisition", "tech acquisition", "India acquisition", "Europe acquisition",
        "bank acquisition", "mining acquisition",
    ]
    when = f" when:{max(8, lookback_days)}d"
    cand = {}
    for q in queries:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q + when, "hl": "en-US", "gl": "US", "ceid": "US:en"}
        )
        try:
            raw = fetch(url, timeout=20)
            root = ET.fromstring(raw)
        except Exception as e:
            health.append({"source": f"Google News history: {q}", "ok": False, "error": str(e)[:120]})
            continue
        for it in root.findall(".//item"):
            full_title = clean_title(it.findtext("title") or "")
            link = it.findtext("link") or ""
            if not full_title or not link:
                continue
            if " - " not in full_title:
                continue
            title, outlet = full_title.rsplit(" - ", 1)
            outlet_l = clean_title(outlet).lower()
            if outlet_l not in outlet_names:
                continue
            if not is_ma_title(title):
                continue
            pub = parse_datetime(it.findtext("pubDate") or "")
            if not pub or pub < now - timedelta(days=lookback_days + 2):
                continue
            key = clean_title(title).lower()
            if key not in cand:
                cand[key] = {"title": clean_title(title), "gurl": link, "published": pub, "outlet": outlet}
        time.sleep(0.2)
    keys = list(cand)[:110]
    out = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(_decode_google_link, cand[k]["gurl"]): k for k in keys}
        for fut in as_completed(futs):
            k = futs[fut]
            try:
                real = fut.result()
            except Exception:
                continue
            if not real:
                continue
            m = source_meta(real)
            if not m:
                continue
            c = cand[k]
            out.append({"title": c["title"], "url": real, "published": c["published"],
                        "origin": f"gnews:{c['outlet']}"})
            if len(out) >= 90:
                break
    health.append({"source": "Google News history", "ok": len(out) > 0, "items": len(out),
                   "detail": f"{len(cand)} M&A leads, {len(out)} resolved to credible domains"})
    return out


def fetch_all_leads(now: datetime, health: list, lookback_days: int = 7, google_history: bool = False):
    cutoff = now - timedelta(days=lookback_days, hours=6)
    articles = []
    seen = set()

    def add(a, meta=None, origin="", official=False, generic=False, **extra):
        url = clean_url(a.get("url") or "")
        if not url or url in seen:
            return False
        pub = a.get("published")
        if isinstance(pub, str):
            pub = parse_datetime(pub)
        if pub and pub < cutoff:
            return False
        title = clean_title(a.get("title") or "")
        if not title:
            return False
        m = meta or source_meta(url)
        seen.add(url)
        item = {
            "title": title, "url": url,
            "published": pub or now,
            "meta": m, "official": official or bool(m and m["kind"] == "official"),
            "generic": generic, "origin": origin,
        }
        item.update(extra)
        articles.append(item)
        return True

    # Bing News searches
    bing_ok = 0
    bing_items = 0
    for q in BING_QUERIES:
        try:
            res = fetch_bing_news(q)
            bing_ok += 1
            bing_items += len(res)
            for a in res:
                add(a, origin=f"bing:{q}")
        except Exception as e:
            health.append({"source": f"Bing News: {q}", "ok": False, "error": str(e)[:140]})
        time.sleep(0.25)
    health.append({"source": "Bing News search", "ok": bing_ok > 0, "items": bing_items,
                   "detail": f"{bing_ok}/{len(BING_QUERIES)} queries"})

    # RSS feeds
    rss_ok = 0
    rss_items = 0
    for name, url in RSS_FEEDS:
        try:
            raw = fetch(url, timeout=20)
            items = parse_rss_items(raw)
            rss_ok += 1
            rss_items += len(items)
            for a in items:
                add(a, origin=f"rss:{name}")
        except Exception as e:
            health.append({"source": f"RSS: {name}", "ok": False, "error": str(e)[:140]})
        time.sleep(0.2)
    health.append({"source": "RSS feeds", "ok": rss_ok > 0, "items": rss_items,
                   "detail": f"{rss_ok}/{len(RSS_FEEDS)} feeds"})

    # SEC EDGAR filings (primary documents). Prioritise companies that already
    # appear in the news leads, so major public deals are not crowded out.
    news_tokens = set()
    for a in articles:
        if a.get("meta") and a["meta"]["kind"] == "news" and is_ma_title(a["title"]):
            news_tokens.update(t for t in sig_tokens(a["title"]) if len(t) >= 3)
    sec_leads = fetch_sec_leads(now, health, news_tokens=news_tokens, lookback_days=lookback_days)
    sec_added = 0
    for a in sec_leads:
        if add(a, meta=a.get("meta"), origin="sec", official=True,
               generic=a.get("generic", False), form=a.get("form"), company=a.get("company")):
            sec_added += 1
    health.append({"source": "SEC EDGAR filings", "ok": True, "items": sec_added,
                   "detail": "primary documents parsed"})

    if google_history and lookback_days >= 8:
        try:
            gh = fetch_google_history(now, lookback_days, health)
            for a in gh:
                add(a, origin=a.get("origin", "gnews"))
        except Exception as e:
            health.append({"source": "Google News history", "ok": False, "error": str(e)[:140]})
    return articles

# ---------------------------------------------------------------------------
# Clustering + corroboration
# ---------------------------------------------------------------------------
MONEY_RE = re.compile(
    r"(?i)(?:(?:US|U|C|A|S|HK|NZ)\$|[$€£₹¥]|Rs\.?)\s?\d[\d,.]*"
    r"(?:\s?[- ]?\s?(?:billion|bn|million|mn|trillion|b|crore|cr|lakh|m))?"
)


def money_variants(title: str):
    return [re.sub(r"\s+", " ", m).strip() for m in MONEY_RE.findall(title or "")]


def normalize_money(m: str):
    x = re.sub(r"[\s,]", "", m.lower()).replace("-", "")
    x = re.sub(r"(?<=\d)(?:billion|bn|b)$", "billion", x)
    x = re.sub(r"(?<=\d)(?:million|mn|m)$", "million", x)
    x = re.sub(r"(?<=\d)(?:trillion|tn|t)$", "trillion", x)
    x = re.sub(r"^rs\.?", "₹", x).replace("inr", "₹")
    return x


SUBJECT_RE = re.compile(
    r"(?i)^([A-Z0-9][^:]{1,75}?)\s+(?:to|will|plans?|agrees?|agreed|completes?|closes?|"
    r"finali[sz]es?|buys?|acquires?|purchases?|takes? over|merges?|is set|set|is|are|has|"
    r"signs?|strikes?|proposes?|secures?|wins?|gets?|receives?|files?|submits?|makes?|"
    r"launches?|nears?|weighs?|considers?|explores?|mulls?|rejects?|rebuffs?|declines?|"
    r"turns?|spurns?|abandons?|withdraws?|drops?|lands?|named|selected)\b"
)


class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def build_idf(articles):
    df = {}
    for a in articles:
        for t in a["tokens"]:
            df[t] = df.get(t, 0) + 1
    n = max(1, sum(1 for a in articles if a["tokens"]))
    return {t: math.log((n + 1) / (c + 0.5)) + 0.1 for t, c in df.items()}, df


def similar_tokens(ta, tb, idf, min_shared=2, threshold=3.6):
    shared = ta & tb
    if len(shared) < min_shared:
        return False
    score = sum(idf.get(t, 0.2) for t in shared)
    return score >= threshold


def tokenize_article(a):
    ctoks = []
    if a.get("company"):
        cplain = re.sub(r"\s*\([A-Z0-9.,\- ]+\)\s*$", "", a["company"]).strip()
        ctoks = [t for t in sig_tokens(cplain) if len(t) >= 3]
    a["company_tokens"] = set(ctoks)
    if a.get("generic"):
        a["tokens"] = set()
        a["subject_tokens"] = set()
        a["subject_first"] = ""
        return a
    a["tokens"] = set(sig_tokens(a["title"]))
    msub = SUBJECT_RE.match(clean_title(a["title"]))
    sub_list = sig_tokens(msub.group(1)) if msub else []
    a["subject_tokens"] = set(sub_list)
    a["subject_first"] = sub_list[0] if sub_list else ""
    return a


def get_clusters(articles, idf, df):
    n = len(articles)
    dsu = DSU(n)
    token_sets = [a["tokens"] for a in articles]
    for i in range(n):
        if not token_sets[i]:
            continue
        for j in range(i + 1, n):
            shared = token_sets[i] & token_sets[j]
            if len(shared) >= 2 and similar_tokens(token_sets[i], token_sets[j], idf):
                dsu.union(i, j)
            elif len(shared) == 1:
                t = next(iter(shared))
                if (len(t) >= 5 and idf.get(t, 0) >= 2.5
                        and articles[i].get("subject_first") == t
                        and articles[j].get("subject_first") == t):
                    dsu.union(i, j)
    groups = {}
    for i in range(n):
        groups.setdefault(dsu.find(i), []).append(i)
    clusters = [list(v) for v in groups.values()]

    # Attach generic SEC filing labels (e.g. "SYSCO CORP - Form 8-K filing")
    # to the single news cluster that names that company.
    generic_idx = [i for i, a in enumerate(articles) if a.get("generic") and a.get("company_tokens")]
    for gi in generic_idx:
        gtoks = {t for t in articles[gi]["company_tokens"] if len(t) >= 3}
        if not gtoks:
            continue
        scored = []
        for ci, idxs in enumerate(clusters):
            if not any(token_sets[k] for k in idxs):
                continue
            union_toks = set()
            for k in idxs:
                union_toks |= token_sets[k]
            shared = gtoks & union_toks
            if not shared:
                continue
            good = [t for t in shared if len(t) >= 5 and idf.get(t, 0) >= 2.6 and df.get(t, 99) <= 6]
            if good:
                scored.append((sum(idf[t] for t in good), len(good), ci))
        if not scored:
            continue
        scored.sort(reverse=True)
        if len(scored) >= 2 and scored[0][0] <= scored[1][0] * 1.25:
            continue
        ci = scored[0][2]
        for k, idxs in enumerate(clusters):
            if gi in idxs and k != ci:
                idxs.remove(gi)
        if gi not in clusters[ci]:
            clusters[ci].append(gi)
    clusters = [sorted(v, key=lambda k: articles[k]["published"], reverse=True)
                for v in clusters if any(not articles[k].get("generic") for k in v)]
    return clusters


def cluster_stats(arts):
    official = set()
    news = set()
    for a in arts:
        m = a.get("meta")
        if not m:
            continue
        if m["kind"] == "official":
            official.add(m["domain"])
        else:
            news.add(m["domain"])
    verified = (len(official) >= 1 and len(news) >= 1) or len(news) >= 2 or len(official) >= 2
    return official, news, verified


def dedupe_sources(arts):
    """One best document per credible domain (official docs included)."""
    best = {}
    for a in arts:
        m = a.get("meta")
        if not m:
            continue
        dom = m["domain"]
        # prefer a concrete headline over a generic filing label, then higher tier, then newer
        score = (
            0 if a.get("generic") else 2,
            m["weight"],
            a["published"].timestamp() if a.get("published") else 0,
        )
        if dom not in best or score > best[dom][0]:
            best[dom] = (score, a)
    out = [v[1] for v in best.values()]
    out.sort(key=lambda a: (
        0 if a["meta"]["kind"] == "official" else 1,
        -a["meta"]["weight"],
        -(a["published"].timestamp() if a.get("published") else 0),
    ))
    return out


def cluster_tokens_ranked(arts, idf, df):
    score = {}
    for a in arts:
        if a.get("generic"):
            continue
        subj = a.get("subject_tokens", set())
        first = a.get("subject_first", "")
        for t in a["tokens"]:
            if len(t) < 3:
                continue
            w = idf.get(t, 0.2)
            if t in subj:
                w *= 1.8
            if t == first:
                w *= 1.3
            score[t] = score.get(t, 0.0) + w
    return sorted(score.keys(), key=lambda t: (-score[t], -len(t)))


def enrich_cluster(arts, articles, all_tokens, idf, df, cutoff, now, bing_cache,
                   global_seen_urls, max_queries=2):
    ranked = cluster_tokens_ranked(arts, idf, df)
    if not ranked:
        return 0
    t1 = ranked[0]
    second = [t for t in ranked[1:] if t != t1 and len(t) >= 3]
    queries = []
    if second:
        queries.append(f'"{t1}" "{second[0]}"')
    if len(second) >= 2:
        queries.append(f'"{t1}" "{second[1]}"')
    elif second:
        queries.append(f'"{t1}" "{second[0]}" acquisition')
    added = 0
    existing_sets = [a["tokens"] for a in arts]
    ctoks_union = set()
    for a in arts:
        if a.get("generic"):
            ctoks_union |= a.get("company_tokens", set())
    added = 0
    for q in queries[:max_queries]:
        try:
            if q in bing_cache:
                res = bing_cache[q]
            else:
                res = fetch_bing_news(q)
                bing_cache[q] = res
        except Exception:
            continue
        for r in res:
            url = clean_url(r.get("url") or "")
            if not url or url in global_seen_urls:
                continue
            pub = r.get("published")
            if not pub or pub < cutoff:
                continue
            title = clean_title(r.get("title") or "")
            if not is_ma_title(title):
                continue
            meta = source_meta(url)
            if not meta:
                continue
            toks = set(sig_tokens(title))
            ok = any(similar_tokens(toks, es, idf) for es in existing_sets)
            if not ok and ctoks_union:
                shared_c = ctoks_union & toks
                if shared_c and any(idf.get(t, 0) >= 2.5 for t in shared_c):
                    ok = True
            if not ok:
                continue
            item = {
                "title": title, "url": url, "published": pub, "meta": meta,
                "official": meta["kind"] == "official", "generic": False,
                "origin": "bing-enrich", "tokens": toks, "company_tokens": set(),
            }
            arts.append(item)
            existing_sets.append(toks)
            global_seen_urls.add(url)
            added += 1
    return added


STATUS_ORDER = {"completed": 5, "rejected": 4, "approved": 3, "bid": 2, "reported": 1, "announced": 0}


def build_deal(arts, idf, df, now):
    all_credible = dedupe_sources(arts)
    official, news, verified = cluster_stats(all_credible)
    if not verified:
        return None
    text_sources = [a for a in all_credible if not a.get("generic")]
    if not text_sources:
        return None
    if any(DEAD_RE.search(a["title"]) for a in text_sources):
        return None
    statuses = [classify_status(a["title"]) for a in text_sources]
    status = max(statuses, key=lambda s: STATUS_ORDER.get(s, 0))
    if status == "reported" and not official:
        return None
    if status == "reported" and official:
        status = "announced"

    def title_rank(a):
        bad = 1 if a["title"].rstrip().endswith("?") else 0
        status_match = 0 if classify_status(a["title"]) == status else 1
        return (
            bad,
            status_match,
            0 if a["meta"]["kind"] == "official" else 1,
            -a["meta"]["weight"],
            -(a["published"].timestamp() if a.get("published") else 0),
        )

    # Canonical headline: a headline matching the cluster's verified status first,
    # then an official document headline, otherwise high-tier credible news.
    # Never re-written.
    title_candidates = [a for a in text_sources if len(a["title"]) >= 20]
    if not title_candidates:
        return None
    canonical = min(title_candidates, key=title_rank)
    # Avoid choosing an all-gates/very short generic label if there is a full headline
    if len(canonical["title"].split()) < 4:
        longer = [a for a in title_candidates if len(a["title"].split()) >= 5]
        if longer:
            canonical = min(longer, key=title_rank)
    title = canonical["title"]
    kind = deal_kind(title)

    # Sources: one best document per credible domain, max 6, official first.
    sources = all_credible[:6]
    src_out = []
    for a in sources:
        m = a["meta"]
        src_out.append({
            "name": m["name"],
            "domain": m["domain"],
            "tier": m["kind"],
            "label": m["label"],
            "title": a["title"],
            "url": a["url"],
            "published": iso(a["published"]),
        })

    # Quoted money figures across headlines (never converted or invented).
    figures = []
    seen_fig = set()
    src_fig_sets = []
    for a in text_sources:
        ms = money_variants(a["title"])
        norms = set()
        for m in ms:
            k = normalize_money(m)
            if not k:
                continue
            norms.add(k)
            if k not in seen_fig:
                seen_fig.add(k)
                figures.append(m)
        if norms:
            src_fig_sets.append(norms)
    figure_conflict = False
    for i in range(len(src_fig_sets)):
        for j in range(i + 1, len(src_fig_sets)):
            if src_fig_sets[i].isdisjoint(src_fig_sets[j]):
                figure_conflict = True
                break
        if figure_conflict:
            break

    official_count = len(official)
    news_count = len(news)
    if official_count >= 1 and news_count >= 1:
        if "sec.gov" in official:
            verification = "SEC filing + news"
        else:
            verification = "Company release + news"
    elif news_count >= 2:
        verification = "Multiple credible outlets"
    else:
        verification = "Multiple official documents"

    latest = max(a["published"] for a in all_credible)
    earliest = min(a["published"] for a in all_credible)
    digest = hashlib.sha1((re.sub(r"\W+", " ", title.lower()).strip()).encode()).hexdigest()[:12]
    return {
        "id": digest,
        "title": title,
        "primary_url": canonical["url"],
        "primary_source": canonical["meta"]["name"],
        "status": status,
        "kind": kind,
        "date": iso(latest),
        "first_seen": iso(earliest),
        "verification": verification,
        "official_count": official_count,
        "news_count": news_count,
        "has_sec": "sec.gov" in official,
        "figures": figures[:6],
        "figure_conflict": figure_conflict,
        "sources": src_out,
    }


def collect(now: datetime, max_enrich: int = 200, force: bool = False,
            min_deals: int = 5, out: Path = None, debug_out: Path = None,
            lookback_days: int = 7, archive_days: int = 400,
            briefs_path: Path = None, google_history: bool = False,
            skip_enrich: bool = False):
    health = []
    raw = fetch_all_leads(now, health, lookback_days=lookback_days, google_history=google_history)
    cutoff = now - timedelta(days=lookback_days, hours=6)
    seen_urls = set()
    cand = []
    for a in raw:
        url = clean_url(a.get("url") or "")
        if not url or url in seen_urls:
            continue
        pub = a.get("published")
        if not isinstance(pub, datetime):
            pub = parse_datetime(str(pub)) if pub else None
        if not pub or pub < cutoff:
            continue
        a["url"] = url
        a["published"] = pub
        m = a.get("meta") or source_meta(url)
        if not m:
            continue
        a["meta"] = m
        a["official"] = m["kind"] == "official" or bool(a.get("official"))
        is_generic = bool(a.get("generic"))
        if is_generic and m["kind"] != "official":
            continue
        if not is_generic and not is_ma_title(a["title"]):
            continue
        # A generic SEC filing label only counts when it is attached to a real deal cluster.
        if is_generic and not a.get("company"):
            continue
        tokenize_article(a)
        if not a["tokens"] and not a.get("company_tokens"):
            continue
        seen_urls.add(url)
        cand.append(a)

    health.append({"source": "Relevance filter", "ok": True, "items": len(cand),
                   "detail": f"{len(raw)} leads fetched, {len(cand)} M&A-relevant with allowed sources"})

    idf, df = build_idf(cand)
    clusters = get_clusters(cand, idf, df)
    cluster_arts = []
    for idxs in clusters:
        arts = [cand[i] for i in idxs]
        if any(DEAD_RE.search(a["title"]) for a in arts if not a.get("generic")):
            continue
        if not any((not a.get("generic")) and is_ma_title(a["title"]) for a in arts):
            continue
        off, news, ver = cluster_stats(dedupe_sources(arts))
        if not (off or news):
            continue
        cluster_arts.append(arts)

    bing_cache = {}
    enriched_queries = 0
    enrich_candidates = []
    for arts in cluster_arts:
        off, news, ver = cluster_stats(dedupe_sources(arts))
        if ver and len(news) >= 2:
            continue
        if ver and len(off) >= 2:
            continue
        if not (off or news):
            continue
        enrich_candidates.append(arts)
    enrich_candidates.sort(key=lambda arts: (
        0 if any(a["meta"]["kind"] == "official" for a in arts) else 1,
        -len(arts),
        -max(a["published"].timestamp() for a in arts),
    ))
    for arts in enrich_candidates[:max_enrich]:
        enrich_cluster(arts, cand, None, idf, df, cutoff, now, bing_cache,
                       seen_urls, max_queries=1)
        enriched_queries += 2
    if enrich_candidates:
        health.append({"source": "Corroboration search", "ok": True,
                       "items": len(bing_cache),
                       "detail": f"checked {min(len(enrich_candidates), max_enrich)} single-source leads"})

    deals = []
    seen_ids = set()
    cluster_debug = []
    for arts in cluster_arts:
        d = build_deal(arts, idf, df, now)
        cluster_debug.append({
            "titles": [a["title"] for a in arts[:10]],
            "domains": sorted({a["meta"]["domain"] for a in arts if a.get("meta")}),
            "verified": bool(d),
            "deal_id": d["id"] if d else None,
        })
        if not d or d["id"] in seen_ids:
            continue
        seen_ids.add(d["id"])
        deals.append(d)
    deals.sort(key=lambda d: (d["date"], d["official_count"], len(d["sources"])), reverse=True)

    # Keep older verified deals in an archive (merged from the previous snapshot).
    recent_cutoff = now - timedelta(days=7, hours=6)
    archive_cutoff = now - timedelta(days=archive_days)
    merged = {d["id"]: d for d in deals}
    if out is not None and out.exists():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        for od in old.get("deals") or []:
            if not isinstance(od, dict) or not od.get("id") or od["id"] in merged:
                continue
            if od.get("status") == "reported" or not is_ma_title(od.get("title") or ""):
                continue
            ref = parse_datetime(od.get("first_seen") or od.get("date") or "")
            if ref and ref < archive_cutoff:
                continue
            od.pop("archived", None)
            merged[od["id"]] = od
    deals = list(merged.values())
    for d in deals:
        ref = parse_datetime(d.get("first_seen") or d.get("date") or "")
        d["archived"] = bool(ref and ref < recent_cutoff)
    deals.sort(key=lambda d: (d.get("date") or "", d.get("official_count") or 0, len(d.get("sources") or [])), reverse=True)
    deals = deals[:600]

    if not skip_enrich:
        try:
            import enrich as enrich_mod
            if briefs_path is None and out is not None:
                briefs_path = out.parent / "briefs.json"
            enrich_mod.enrich_payload({"deals": deals}, cache_path=briefs_path)
        except Exception as e:
            health.append({"source": "Enrichment", "ok": False, "error": str(e)[:140]})

    # Every tracked deal must name both sides; drop incomplete ones instead of
    # publishing blank acquirer/target fields (and failing the snapshot checks).
    incomplete = [d for d in deals
                  if not ((d.get("acquirer") or {}).get("name") and (d.get("target") or {}).get("name"))]
    if incomplete:
        bad_ids = {d["id"] for d in incomplete}
        deals = [d for d in deals if d["id"] not in bad_ids]
        health.append({
            "source": "Party completeness", "ok": True, "items": len(incomplete),
            "detail": f"dropped {len(incomplete)} deal(s) missing a named acquirer or target"
                      + (f" (e.g. {incomplete[0].get('title','')[:70]})" if incomplete else ""),
        })

    archived_count = sum(1 for d in deals if d.get("archived"))
    outlets = set()
    source_links = 0
    for d in deals:
        for s in d.get("sources") or []:
            outlets.add(s["domain"])
            source_links += 1
    stats = {
        "deals": len(deals),
        "recent_deals": len(deals) - archived_count,
        "archived_deals": archived_count,
        "source_links": source_links,
        "outlets": len(outlets),
        "official_deals": sum(1 for d in deals if d["official_count"] > 0),
        "news_only_deals": sum(1 for d in deals if d["official_count"] == 0),
        "leads_checked": len(raw),
        "relevance_filtered": len(cand),
        "queries": len(BING_QUERIES) + len(SEC_QUERIES) + len(RSS_FEEDS) + len(bing_cache),
    }
    payload = {
        "generated_at": iso(now),
        "window_days": 7,
        "recent_window_days": 7,
        "archive_days": archive_days,
        "stats": stats,
        "health": health[:80],
        "deals": deals,
    }
    if debug_out is not None:
        Path(debug_out).write_text(json.dumps({
            "clusters": cluster_debug,
            "cand": [{"title": a["title"], "origin": a.get("origin"), "domain": a["meta"]["domain"]} for a in cand],
        }, ensure_ascii=False, indent=1), encoding="utf-8")
    if out is not None:
        if len(deals) < min_deals and out.exists() and not force:
            print(f"refusing to replace {out}: only {len(deals)} deals (< {min_deals}); keeping previous snapshot", file=sys.stderr)
            return payload, False
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(out.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(out)
    return payload, True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="site/data/deals.json")
    ap.add_argument("--now", default="")
    ap.add_argument("--min-deals", type=int, default=5)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--max-enrich", type=int, default=200)
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--debug-out", default="")
    ap.add_argument("--lookback-days", type=int, default=7)
    ap.add_argument("--archive-days", type=int, default=400)
    ap.add_argument("--briefs", default="")
    ap.add_argument("--google-history", action="store_true")
    ap.add_argument("--skip-enrich", action="store_true")
    args = ap.parse_args(argv)
    now = parse_datetime(args.now) if args.now else datetime.now(timezone.utc)
    if now is None:
        now = datetime.now(timezone.utc)
    out = Path(args.out)
    briefs = Path(args.briefs) if args.briefs else (out.parent / "briefs.json")
    payload, wrote = collect(now, max_enrich=args.max_enrich, force=args.force,
                             min_deals=args.min_deals, out=out,
                             debug_out=Path(args.debug_out) if args.debug_out else None,
                             lookback_days=args.lookback_days, archive_days=args.archive_days,
                             briefs_path=briefs, google_history=args.google_history,
                             skip_enrich=args.skip_enrich)
    s = payload["stats"]
    print(f"deals={s['deals']} official={s['official_deals']} news_only={s['news_only_deals']} "
          f"sources={s['source_links']} outlets={s['outlets']} leads={s['leads_checked']} "
          f"filtered={s['relevance_filtered']} wrote={wrote}")
    if args.summary:
        for d in payload["deals"]:
            print(f"- [{d['status']:9}] {d['verification']:23} {len(d['sources'])} | {d['title'][:130]}")
    errors = [h for h in payload["health"] if not h.get("ok")]
    if errors:
        print(f"health: {len(errors)} source errors (first: {errors[0]['source']}: {errors[0].get('error','')[:100]})", file=sys.stderr)
    return 0 if wrote else 2


if __name__ == "__main__":
    raise SystemExit(main())
