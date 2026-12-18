#!/usr/bin/env python3
"""DealProof enrichment: plain-English deal briefings from the linked sources.

No generative model is used. Summaries are templated from structured fields,
and company/deal details are quoted from pages we fetched. Cached by deal id.
"""
from __future__ import annotations

import html
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

import details as details_mod

VERSION = 13
NAME_FIX = {
    "wesbild and richmond hill": "Wesbild and Richmond Hill",
    "affiliates of lkcm headwater investments": "Affiliates of LKCM Headwater Investments",
    "astrazeneca": "AstraZeneca",
    "umios": "Umios",
    "webuy": "WeBuy",
    "jetro restaurant": "Jetro Restaurant Depot",
}
TITLE_FIX = {
    "3586d4541470": "Sysco Completes Acquisition of Jetro Restaurant Depot",
}
WIKI_ALIASES = {
    "gsk": "GSK plc",
    "iridium": "Iridium Communications",
    "first majestic": "First Majestic Silver",
    "motherson": "Samvardhana Motherson",
    "umios": "Umios",
    "cgi": "CGI Inc.",
    "cgi inc": "CGI Inc.",
    "newmark": "Newmark Group",
    "trump media": "Trump Media & Technology Group",
    "targa": "Targa Resources",
    "high liner": "High Liner Foods",
}
UA_BROWSER = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
UA_SEC = "DealProof/1.0 (M&A source verification; contact kyto@agentmail.to)"

MONEY_RE = re.compile(
    r"(?:(?:US|U|C|A|S|HK|NZ)\$|[$€£₹¥]|(?<![A-Za-z])Rs\.?)\s?\d[\d,]*(?:\.\d+)?"
    r"(?:\s?[- ]?\s?(?:billion|bn|million|mn|trillion|b|crore|cr|lakh|m))?",
    re.I,
)

COUNTRIES = {
    "United States": ["united states", "u.s.", "u.s.-based", "us-based", "american", "usa", "new york", "texas", "california", "massachusetts", "waltham", "boston", "chicago", "new jersey", "florida", "miami", "atlanta", "dallas", "houston", "detroit", "philadelphia", "seattle", "san francisco", "palo alto", "charlotte", "milwaukee", "denver", "san diego", "austin", "pennsylvania", "missouri", "ohio", "illinois", "georgia", "virginia", "washington", "oregon", "arizona", "colorado", "connecticut", "kansas", "kentucky", "maryland", "michigan", "minnesota", "mississippi", "nevada", "new mexico", "north carolina", "south carolina", "tennessee", "utah", "wisconsin", "king of prussia"],
    "United Kingdom": ["united kingdom", "uk-based", "uk ", "british", "britain", "england", "london", "scotland", "wales"],
    "Canada": ["canada", "canadian", "toronto", "ontario", "quebec", "vancouver", "montreal", "calgary", "alberta", "yellowknife", "northwest territories", "british columbia", "manitoba", "saskatchewan", "nova scotia"],
    "India": ["india", "indian", "mumbai", "delhi", "new delhi", "bengaluru", "bangalore", "chennai", "kolkata", "hyderabad", "gurugram", "noida"],
    "Japan": ["japan", "japanese", "tokyo", "osaka"],
    "China": ["china", "chinese", "beijing", "shanghai", "shenzhen", "guangzhou"],
    "Hong Kong": ["hong kong", "hongkong"],
    "South Korea": ["south korea", "korean", "seoul"],
    "Taiwan": ["taiwan", "taiwanese", "taipei"],
    "Singapore": ["singapore", "singaporean"],
    "Malaysia": ["malaysia", "malaysian", "kuala lumpur"],
    "Indonesia": ["indonesia", "indonesian", "jakarta"],
    "Philippines": ["philippines", "philippine", "filipino", "manila"],
    "Vietnam": ["vietnam", "vietnamese", "hanoi", "ho chi minh"],
    "Thailand": ["thailand", "thai", "bangkok"],
    "Australia": ["australia", "australian", "sydney", "melbourne", "perth", "brisbane"],
    "New Zealand": ["new zealand", "auckland", "wellington"],
    "Oman": ["oman", "omani", "muscat"],
    "United Arab Emirates": ["united arab emirates", "uae", "emirati", "dubai", "abu dhabi"],
    "Saudi Arabia": ["saudi arabia", "saudi", "riyadh", "jeddah"],
    "Qatar": ["qatar", "qatari", "doha"],
    "Kuwait": ["kuwait", "kuwaiti"],
    "Bahrain": ["bahrain", "bahraini"],
    "Israel": ["israel", "israeli", "tel aviv", "jerusalem"],
    "Turkey": ["turkey", "turkish", "istanbul", "ankara"],
    "Egypt": ["egypt", "egyptian", "cairo"],
    "South Africa": ["south africa", "south african", "johannesburg", "cape town"],
    "Nigeria": ["nigeria", "nigerian", "lagos", "abuja"],
    "Kenya": ["kenya", "kenyan", "nairobi"],
    "Morocco": ["morocco", "moroccan", "casablanca"],
    "Germany": ["germany", "german", "berlin", "munich", "frankfurt", "hamburg", "stuttgart", "cologne", "dusseldorf"],
    "France": ["france", "french", "paris", "lyon", "marseille", "toulouse"],
    "Netherlands": ["netherlands", "dutch", "amsterdam", "rotterdam", "the hague", "utrecht"],
    "Belgium": ["belgium", "belgian", "brussels", "antwerp"],
    "Switzerland": ["switzerland", "swiss", "zurich", "geneva", "basel", "zug"],
    "Austria": ["austria", "austrian", "vienna"],
    "Spain": ["spain", "spanish", "madrid", "barcelona"],
    "Portugal": ["portugal", "portuguese", "lisbon", "porto"],
    "Italy": ["italy", "italian", "milan", "rome", "turin"],
    "Sweden": ["sweden", "swedish", "stockholm", "gothenburg"],
    "Norway": ["norway", "norwegian", "oslo"],
    "Denmark": ["denmark", "danish", "copenhagen"],
    "Finland": ["finland", "finnish", "helsinki"],
    "Ireland": ["ireland", "irish", "dublin"],
    "Poland": ["poland", "polish", "warsaw", "krakow"],
    "Czech Republic": ["czech", "prague"],
    "Hungary": ["hungary", "hungarian", "budapest"],
    "Romania": ["romania", "romanian", "bucharest"],
    "Greece": ["greece", "greek", "athens"],
    "Luxembourg": ["luxembourg"],
    "Iceland": ["iceland", "icelandic", "reykjavik"],
    "Brazil": ["brazil", "brazilian", "sao paulo", "rio de janeiro"],
    "Mexico": ["mexico", "mexican", "mexico city", "monterrey"],
    "Argentina": ["argentina", "argentine", "buenos aires"],
    "Chile": ["chile", "chilean", "santiago"],
    "Colombia": ["colombia", "colombian", "bogota"],
    "Peru": ["peru", "peruvian", "lima"],
}

SECTORS = {
    "Technology": ["software", "technology", "tech company", "artificial intelligence", "genai", "cloud", "saas", "cybersecurity", "semiconductor", "chipmaker", "semiconductors", "data center", "data centre", "internet", "digital platform", "adtech", "machine learning", "automation software", "it services", "information technology", "software-as-a-service", "digital services"],
    "Healthcare & Pharma": ["pharma", "biotech", "biopharma", "therapeutic", "drug", "clinical", "medical", "healthcare", "health care", "hospital", "health system", "life sciences", "diagnostic", "vaccine", "oncology", "obesity", "epilepsy", "respiratory", "biologics", "medtech", "medical device"],
    "Energy & Utilities": ["energy", "solar", "renewable energy", "oil and gas", "oil", "natural gas", "gas pipeline", "pipeline", "power plant", "electricity", "wind farm", "battery", "nuclear", "utility", "utilities", "photovoltaic", "lng", "refinery", "hydrogen", "energy storage"],
    "Financial Services": ["bank", "banking", "insurance", "asset management", "investment advisor", "wealth management", "brokerage", "capital markets", "equities", "credit", "lender", "fintech", "advisory firm", "investment firm", "investment bank", "fund management", "payments", "stock exchange", "private equity", "financial services"],
    "Industrials & Manufacturing": ["industrial", "manufactur", "gears", "machinery", "equipment", "engineering", "building products", "electrical", "automation", "flow control", "components", "factory", "aerospace components", "packaging", "power tools", "electric motors"],
    "Materials & Mining": ["mining", "silver", "gold", "copper", "minerals", "metals", "materials", "chemical", "steel", "aluminum", "aluminium", "lithium", "rare earth", "timber", "forest products"],
    "Consumer & Retail": ["retail", "consumer", "food", "beverage", "ice cream", "restaurant", "apparel", "e-commerce", "supermarket", "grocery", "cosmetic", "fashion", "furniture", "home goods", "sportsman", "outdoor retailer", "sporting goods", "wholesale club", "tobacco", "cigarette", "vaping", "nicotine", "spirits", "beer", "beverages"],
    "Media & Telecom": ["media company", "media business", "entertainment", "music", "telecom", "telecommunications", "broadcast", "publishing", "advertising", "streaming", "television", "cable", "film", "radio", "newspaper", "magazine", "social platform"],
    "Real Estate & Construction": ["real estate", "property", "reit", "construction", "homebuilder", "realty", "commercial real estate", "cre firm", "architecture"],
    "Transport & Logistics": ["aviation", "airline", "airport", "logistics", "shipping", "freight", "rail", "transport", "trucking", "maritime", "supply chain"],
    "Aerospace & Defense": ["aerospace", "defense", "defence", "space", "satellite", "missile", "avionics"],
    "Automotive": ["automotive", "vehicle", "car maker", "automaker", "adas", "self-driving", "electric vehicle", "tire", "auto parts", "brake", "braking", "auto component"],
    "Professional Services": ["consulting", "consultancy", "accounting", "professional services", "staffing", "recruiting", "marketing agency", "legal services", "audit", "tax advisory", "engineering services", "it consultancy", "management consulting"],
    "Food & Agriculture": ["agriculture", "farm", "agri", "seafood", "food", "dairy", "crop", "livestock", "meat", "grain", "aquaculture", "algae"],
    "Hospitality & Leisure": ["hotel", "hospitality", "resort", "travel", "tourism", "leisure", "casino", "restaurant chain", "cruise", "venue"],
    "Chemicals": ["chemical", "specialty chemicals", "coatings", "fertilizer"],
}

SECTOR_NAMES = list(SECTORS.keys())
STATUS_PLAIN = {
    "completed": "Completed means the deal has closed: the buyer now owns the asset or company.",
    "announced": "Announced means the parties have a deal on paper, but it has not closed yet. It can still be voted down, financed differently or blocked by regulators.",
    "approved": "An approval step has passed (shareholders or regulators), but the sources have not said the deal is closed. Closing can still take time.",
    "bid": "A bid is an offer, not a final agreement. The other side can accept, negotiate or walk away.",
    "rejected": "A rejected bid means the offer was turned down. These sources do not describe a completed deal.",
}

BAD_PREFIX_RE = re.compile(
    r"^(?:update\s*\d+\s*[-:]\s*|exclusive\s*[-:]\s*|breaking\s*[-:]\s*|just in\s*[-:]\s*"
    r"|Date:\s*[A-Z][a-z]+\s+\d{1,2},\s+\d{4}\s+(?:[A-Z][A-Z &'-]{3,}\s+UPDATES\s+)?"
    r"|\+?\d[\d\s().-]{6,}\s+\S+@\S+\s+|\S+@\S+\s+"
    r"|\d{1,3}\.\d{1,2}\s+(?=[A-Z])|\d{1,2},\s+20\d\d\s+"
    r"|NNUP:\s*Sticking to the Formula\.\s*|SHOPPER HELP CENTER UPDATES\s+)",
    re.I,
)
STOCK_NOTE_RE = re.compile(
    r"(?i)(?:gets? a buy|new buy stock|what makes .{0,60}(?:a )?(?:new )?buy|zacks rank|"
    r"stocks? to buy|best stocks?|price target|upgraded? (?:to|by)|downgraded? (?:to|by)|"
    r"strong buy|buy rating|analyst notes?|updates? (?:outlook|estimate)|earnings estimate)"
)
DESCRIPTOR_RE = re.compile(
    r"(?i)^(?:the\s+)?(?:(?:us|uk|u\.s\.|british|american|israeli|german|french|japanese|indian|canadian|australian|chinese|korean|malaysian|filipino|filipina|omani|uae|saudi|swiss|dutch|swedish|norwegian|danish|finnish|irish|spanish|italian|brazilian|mexican|singaporean|texas|california|new york)[- ](?:based\s+)?)?"
    r"(?:(?:ai|artificial intelligence|software|tech|technology|fintech|adtech|biotech|pharma|solar|renewable|energy|cloud|data|automotive|aerospace|manufacturing|mining|seafood|healthcare|medical|financial|investment|insurance|consulting|professional|logistics|airline|aviation)\s+){0,2}"
    r"(?:(?:startup|start-up|company|business|firm|producer|developer|maker|manufacturer|provider|operator|distributor|retailer|brand|group|giant|major|leading)\s+)?"
)
TRAILING_PURPOSE_RE = re.compile(
    r"(?i)\s+(?:to|as|after|following|amid|in order to)\s+(?:accelerat\w*|expand\w*|strengthen\w*|deepen\w*|establish\w*|boost\w*|creat\w*|build\w*|hire|hiring|secure\w*|grow\w*|add\w*|bring\w*|driv\w*|extend\w*|broaden\w*|transform\w*|position\w*|capitaliz\w*|purchas\w*|acquir\w*|its\s+expansion|it\s+expands|major\s+European|the\s+next|hunt\w*|speed\w*|tap\w*|win\w*|help\w*|gain\w*|enter\w*|launch\w*|deliver\w*|scale\w*|combine\w*|offer\w*|provide\w*|support\w*|advance\w*|push\w*|reshape\w*|consolidat\w*|capture\w*|turn\w*|move\w*).*$"
)
STAKE_RE = re.compile(
    r"(?i)(?:remaining\s+)?(?:\d{1,3}(?:\.\d+)?\s?%|\d{1,3}(?:\.\d+)?\s+percent|majority|minority|controlling|all remaining|remaining)\s*(?:stake|interest|shareholding|equity)"
)


def clean(s: str) -> str:
    s = html.unescape(s or "")
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2014", " - ").replace("\u2013", " - ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", clean(s).lower()).strip()


def strip_html_title(t: str) -> str:
    t = clean(t)
    for _ in range(3):
        nt = BAD_PREFIX_RE.sub("", t)
        if nt == t:
            break
        t = nt
    return t.strip()


def clean_deal_title(t: str) -> str:
    return strip_html_title(t)


def smart_name(name: str) -> str:
    """Tidy all-caps party names from filings while keeping known spellings/acronyms."""
    if not name:
        return name
    key = norm(name)
    if key in NAME_FIX:
        return NAME_FIX[key]
    if len(name) > 4 and name.isupper() and " " in name.strip():
        small = {"and", "of", "the", "for", "to", "in", "on"}
        acronyms = {"llc": "LLC", "lp": "LP", "llp": "LLP", "plc": "PLC", "usa": "USA", "lkcm": "LKCM", "reit": "REIT"}
        parts = []
        for w in name.title().split():
            lw = w.lower()
            if lw in small:
                parts.append(lw)
            elif lw in acronyms:
                parts.append(acronyms[lw])
            else:
                parts.append(w)
        return " ".join(parts)
    return name


COUNTRY_POSS_RE = re.compile(
    r"(?i)\b(?:philippines|japan|malaysia|indonesia|india|china|south korea|korea|germany|france|uk|britain|us|u\.s\.|canada|australia|israel|oman|uae|saudi arabia|singapore|hong kong|taiwan|brazil|mexico|europe)'s?\s+"
)


def _trim_target(t: str) -> str:
    orig = strip_html_title(t)
    t = orig
    t = re.sub(r"^\s*(?:US\$|U\.S\.\$|EUR|USD|C\$|A\$|Rs\.?|[$€£₹¥])\s?[\d.,]+\s*(?:billion|million|bn|mn|trillion)?\s+", "", t, flags=re.I)
    t = COUNTRY_POSS_RE.sub("", t)
    t = re.sub(r"\s*[,;].*$", "", t).strip()
    t = re.sub(r"\s*:.*$", "", t).strip()
    t = re.sub(r"\s+(?:valued|worth)\s+(?:at|about|around|roughly)?\s*.*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s+(?:in|for)\s+(?:a\s+|an\s+|roughly\s+|about\s+|approximately\s+)?(?:US\$|U\.S\.\$|EUR|USD|C\$|A\$|Rs\.?|[$€£₹¥])\s?[\d.,].*$", "", t, flags=re.I)
    t = re.sub(r"\s+(?:in|for)\s+(?:a\s+|an\s+)?(?:roughly\s+|about\s+)?(?:[$€£₹¥]?\d[\d.,]*\s*(?:billion|million|bn|mn|trillion)?)\s+(?:deal|acquisition|takeover)\b.*$", "", t, flags=re.I)
    t = TRAILING_PURPOSE_RE.sub("", t).strip()
    t = re.sub(r"\s+(?:shows?|says?|explained|analysis|what it means)\b.*$", "", t, flags=re.I).strip()
    t = re.sub(r"^(?:up\s+to\s+)?\d{1,3}(?:\.\d+)?\s?%\s+(?:of|in)\s+", "", t, flags=re.I).strip()
    t = re.sub(r"^(?:a |an |the )?(?:majority|minority|remaining|controlling)?\s*(?:\d{1,3}(?:\.\d+)?\s?%|\d+(?:\.\d+)?\s+percent)?\s*(?:stake|interest)\s+(?:in|of)\s+", "", t, flags=re.I).strip()
    t = re.sub(r"\s+(?:stake|interest|deal)$", "", t, flags=re.I).strip()
    t = re.sub(r"(?i)^(?:european|asian|african|american|global|us|uk|british|german|french|italian|spanish|canadian|australian|japanese|indian|chinese|korean|israeli|dutch|swedish|swiss)\s+(?:firm|company|business|maker|producer|developer|provider|platform|manufacturer|group)\s+", "", t).strip()
    t = re.sub(r"(?i)^(?:specialty\s+chemical|software|tech|technology|renewable|energy|solar|mining|pharma|biotech|healthcare|medical|financial|insurance|consulting|logistics|airline|aviation)\s+(?:maker|producer|developer|provider|platform|firm|company|business)\s+", "", t).strip()
    t = DESCRIPTOR_RE.sub("", t).strip()
    t = re.sub(r"(?i)^(?:it services|it consultancy|professional services|renewables|renewable energy|algae|solar|investment advisor|advisory)\s+(?:firm|platform|company|producer|developer|provider)?\s*", "", t).strip()
    t = t.strip(" .,-")
    if re.fullmatch(r"(?i)(?:advisor|advisory|investment|wealth|firm|company|business|unit|provider|platform|group|deal|target|asset|assets|warehouse)(?:\s+\w+){0,3}", t):
        t2 = re.sub(r"^\s*(?:US\$|[$€£₹¥])[\d.,]+\s*(?:billion|million|bn|mn|trillion)?\s+", "", orig, flags=re.I).strip(" .,-")
        t2 = COUNTRY_POSS_RE.sub("", t2).strip()
        return t2[:90]
    if t.lower() in {"landmark", "acquisition", "its second", "its second acquisition", "the company"} or t.lower().startswith("its second "):
        return ""
    if re.fullmatch(r"[A-Z0-9&.' ]+", t) and len(t) > 4:
        t = smart_name(t.title().replace("'S ", "'s "))
    return smart_name(t[:90].strip())


def _trim_buyer(t: str) -> str:
    t = strip_html_title(t)
    t = re.sub(r"^(?:exclusive|report|breaking|update)\s*[-:]\s*", "", t, flags=re.I).strip()
    t = re.sub(r"^(?:US|U\.S\.|UK|UAE|German|French|Israeli|Indian|Japanese|Canadian|Australian|Chinese|Korean|Omani|Saudi|Swiss|Dutch)[- ]based\s+", "", t, flags=re.I).strip()
    t = t.strip()
    if re.search(r"(?i)['’]s$", t) and t.lower() not in {"kwality wall's", "lowe's", "macy's", "mcdonald's", "tiffany's", "victoria's secret", "trader joe's", "jimmy john's", "carl's jr", "hardee's", "wendy's", "applebee's", "chili's", "denny's", "ben & jerry's", "molly maid'", "harry's"}:
        t = re.sub(r"(?i)['’]s$", "", t).strip()
    t = re.sub(r"\s*\((?:[A-Z]{1,6}(?::\s*[A-Z0-9.]+)?)\)\s*$", "", t).strip()
    t = re.sub(r"\s+(?:US\$|U\.S\.\$|[$€£₹¥])[\d.,]+\s*(?:billion|million|bn|mn|trillion)?\b.*$", "", t, flags=re.I).strip()
    t = re.sub(
        r"(?i)\s+(?:announces?|announced|completes?|completed|closes?|closed|finali[sz](?:e|es|ed)|"
        r"acquires?|acquired|secures?|secured|receives?|received|wins?|won|rejects?|rejected|"
        r"expands?|expanding|signs?\s+term\s+sheet|signs?|signed|files?|filed|submits?|submitted|"
        r"to\s+acquire|to\s+buy|to\s+purchase|proposes?|agrees?|agreed|enters?)\b.*$",
        "", t,
    ).strip()
    return smart_name(t[:90].strip(" .,-"))


def parse_parties(title: str):
    """Best-effort role extraction from the verified headline. Never guesses."""
    t = strip_html_title(title).split(";")[0].strip()
    t = re.sub(r"^(?:update\s*\d+\s*[-:]\s*)", "", t, flags=re.I).strip()

    def out(buyer="", target="", role_note=""):
        b = (_trim_buyer(buyer) if buyer else "").strip(' "\'“”')
        tg = (_trim_target(target) if target else "").strip(' "\'“”')
        if b and re.search(r"(?i)['’]s$", b) and b.lower() not in {"kwality wall's", "lowe's", "macy's", "mcdonald's", "tiffany's", "trader joe's", "jimmy john's", "carl's jr", "hardee's", "wendy's", "applebee's", "chili's", "denny's", "ben & jerry's", "harry's"}:
            b = re.sub(r"(?i)['’]s$", "", b).strip()
        return {
            "buyer": b,
            "target": tg,
            "role_note": role_note,
        }

    m = re.match(r"(?i)^(.+?)\s+announces?\s+(?:the\s+)?(?:(?:strategic|proposed|definitive|landmark)\s+)?(?:acquisition|purchase)\s+of\s+(.+?)\s+by\s+(.+)$", t)
    if m:
        return out(m.group(3), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+announces?\s+(?:the\s+)?(?:(?:strategic|proposed|definitive|landmark)\s+)?(?:acquisition|purchase)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)(?:'s|’s)\s+(?:acquisition|merger|takeover|purchase)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:stockholders?|shareholders?)\s+approve\s+(?:all\s+)?(?:proposals?\s+related\s+to\s+)?(?:the\s+)?(?:proposed\s+)?merger\s+(?:with|of)\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1), "merger")
    m = re.match(r"(?i)^(.+?)\s+(?:secures?|receives?|wins?|gets?)\s+(?:shareholder\s+|stockholder\s+|regulatory\s+)?approval\s+(?:for|of)\s+(?:the\s+)?(?:(?:proposed\s+)?merger|acquisition)\s+(?:with|of)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2), "merger")
    m = re.match(r"(?i)^(.+?)\s+(?:receives?|received|rejects?|rejected|gets?|got|turns?\s+down)\s+.*?(?:bid|offer|proposal|approach|takeover)\s+(?:from|by)\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1))
    m = re.match(r"(?i)^([^:]{2,50}?)(?:\s+crisis)?:\s*(?:US-based\s+|UK-based\s+)?(.+?)\s+submits?\s+.*?(?:acquisition|takeover)\s+(?:proposal|offer|bid)\b", t)
    if m:
        return out(m.group(2), m.group(1))
    m = re.match(r"(?i)^(.+?)\s+(?:receives?|received|wins?|won)\s+.*?(?:approval|clearance).*?\bfor\s+(?:the\s+)?acquisition\s+by\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1))
    m = re.match(r"(?i)^(.+?)\s+(?:stockholders?|shareholders?)\s+approve\s+.*?\bacquisition\s+by\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1))
    m = re.match(r"(?i)^(.+?)\s+(?:receives?|received|wins?|won)\s+(?:required\s+|regulatory\s+|shareholder\s+)*approvals?\s+for\s+(.+?)(?:\s+(?:deal|acquisition|merger|transaction))?$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:completes?|closes?)\s+(.+?)\s+acquisition\b(?:,|\s+to\b|$)", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+enters?\s+.*?\bwith\s+(?:the\s+)?(?:acquisition|purchase)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:completes?|closes?)\s+(?:its\s+)?(?:going-private\s+)?(?:\$?[\d.,]+\s*(?:bn|billion|million|m)?\s+)?(?:purchase|acquisition|buyout)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:completes?|closes?)\s+going-private\s+merger\s+with\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1), "merger")
    m = re.match(r"(?i)^(.+?)\s+(?:completes?|closes?|announces?|announced)\s+(?:going-private\s+)?merger\s+with\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2), "merger")
    m = re.match(r"(?i)^(.+?)\s+(?:agrees?|agreed)\s+to\s+(?:buy|acquire|purchase)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:announces?|announced|completes?|completed|finalizes?|finalized|closes?|closed)\s+(?:the\s+|its\s+)?(?:(?:second|third|fourth|latest|strategic|proposed|landmark|going-private)\s+)?(?:acquisition|merger|purchase)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:expands?|grows?|strengthens?|deepens?|enters?)\b[^.]*?\bwith\s+(?:its\s+)?(?:first\s+)?(?:(?:[\w&'-]+\s+){0,4})?(?:acquisition|purchase)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:expands?|grows?|strengthens?|deepens?)\b[^.]*?\bwith\s+(?:its\s+)?(?:first\s+)?(?:(?:[\w&'-]+\s+){0,4})?acquisition\s*$", t)
    if m:
        return out(m.group(1), "")
    m = re.match(r"(?i)^(.+?)\s+(?:expands?|grows?|strengthens?|deepens?)\b.*?\bwith\s+(?:the\s+)?(?:acquisition|purchase)\s+of\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:to\s+be\s+)?(?:acquired|bought|purchased)\s+by\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1))
    m = re.match(r"(?i)^(.+?)\s+to\s+be\s+taken\s+private\b(.*)$", t)
    if m:
        return out("", m.group(1), "taken private; buyer not named in headline")
    m = re.match(r"(?i)^(.+?)(?:'s|’s)?\s+(?:[^.]{0,45}?)\b(?:bid|offer)\s+to\s+(?:buy|acquire|take\s+over)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:announces?|announced)\s+(?:the\s+)?(?:execution|signing)\s+of\s+(?:a\s+|an\s+)?(?:definitive\s+)?(?:agreement|deal)\s+to\s+(?:acquire|buy|purchase)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:signs?|signed|agrees?|agreed|enters?|entered|announces?|announced)\s+(?:into\s+)?(?:a\s+|an\s+)?(?:definitive\s+)?(?:agreement|deal)\s+(?:to\s+)?(?:buy|acquire|purchase)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:signs?|signed)\s+(?:a\s+)?term\s+sheet\s+to\s+(?:acquire|buy)\s+(?:up\s+to\s+)?(?:\d+(?:\.\d+)?%\s+(?:of|in)\s+)?(.+?)(?:,|$)", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:to\s+)?(?:acquire|buy|purchase)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:acquires?|acquired|buys?|bought|purchases?|purchased|takes?\s+over|took\s+over)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+and\s+(.+?)\s+(?:begin|begins|complete|completes|close|closes|announce|announces|form|forms)\b.*\b(?:acquisition|merger)\b", t)
    if m:
        return out(m.group(1), m.group(2), "merger")
    m = re.match(r"(?i)^(.+?)\b.*\bmerger agreement\s+with\s+(.+)$", t)
    if m:
        return out(m.group(2), m.group(1), "merger")
    m = re.match(r"(?i)^(.+?)\s+signs?\s+term\s+sheet\s+to\s+(?:acquire|buy)\s+(?:up\s+to\s+)?(?:\d+(?:\.\d+)?%\s+(?:of|in)\s+)?(.+?)(?:,|$)", t)
    if m:
        return out(m.group(1), m.group(2))
    m = re.match(r"(?i)^(.+?)\s+(?:completes?\s+|closes?\s+)?(?:merger|merges?|merged)\s+with\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2), "merger")
    m = re.match(r"(?i)^(.+?)\s+(?:makes?|submits?|proposes?)\s+.*?(?:acquisition|takeover)\s+(?:proposal|offer|bid)\s+(?:to|for)\s+(.+)$", t)
    if m:
        return out(m.group(1), m.group(2))
    return out("", "")


def _country_matches(low: str, nw: str):
    rx = re.compile(r"(?<![a-z0-9])" + re.escape(nw) + r"(?![a-z0-9])")
    for m in rx.finditer(low):
        if nw in ("american", "america") and re.search(r"\b(?:latin|south|central|north)\s+$", low[:m.start()]):
            continue
        yield m


def detect_countries(text: str):
    low = " " + norm(text) + " "
    scored = []
    for country, words in COUNTRIES.items():
        hits = 0
        for w in words:
            nw = norm(w)
            if not nw:
                continue
            n = sum(1 for _ in _country_matches(low, nw))
            if n:
                hits += n * max(1, len(nw) // 4)
        if hits:
            scored.append((hits, country))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [c for _, c in scored[:5]]


def first_country(text: str) -> str:
    """Country mentioned earliest in the text (used for 'headquartered in ...' style descriptions)."""
    low = " " + norm(text) + " "
    best = None
    for country, words in COUNTRIES.items():
        for w in words:
            nw = norm(w)
            if not nw:
                continue
            for m in _country_matches(low, nw):
                if best is None or m.start() < best[0]:
                    best = (m.start(), country)
                break
    return best[1] if best else ""


def detect_sectors(text: str):
    low = " " + clean(text).lower() + " "
    scored = []
    for sector, kws in SECTORS.items():
        score = 0
        for kw in kws:
            kw = kw.strip().lower()
            if not kw:
                continue
            if kw == "property" and re.search(r"(?i)intellectual\s+property", low) and not re.search(r"(?i)real\s+estate", low):
                continue
            if len(kw) <= 3:
                pat = r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])"
                if re.search(pat, low):
                    score += 2
            elif kw in low:
                score += min(6, len(kw) // 2)
        if score >= 2:
            scored.append((score, sector))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [s for _, s in scored[:3]]


def extract_stake(text: str):
    m = STAKE_RE.search(text or "")
    if m:
        return clean(m.group(0))
    m = re.search(r"(?i)\b(\d{1,3}(?:\.\d+)?\s?%)\s+of\s+(?:the\s+)?(?:outstanding\s+)?(?:shares|equity|stake|company)", text or "")
    if m:
        return clean(m.group(1))
    m = re.search(r"(?i)\b(\d{1,3}(?:\.\d+)?\s+percent)\s+(?:stake|interest|of)", text or "")
    if m:
        return clean(m.group(1))
    return ""


class _PageParser(HTMLParser):
    BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "td", "section", "article", "blockquote"}
    SKIP_TAGS = {"script", "style", "noscript", "svg", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks = []
        self.buf = []
        self.skip = 0
        self.meta = {}
        self.title = ""

    def flush(self):
        s = clean("".join(self.buf))
        self.buf = []
        if s:
            self.blocks.append(s)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self.skip += 1
            return
        if tag == "meta":
            d = {k.lower(): (v or "") for k, v in attrs}
            key = (d.get("name") or d.get("property") or "").lower()
            if key in ("description", "og:description", "twitter:description") and d.get("content"):
                self.meta.setdefault(key, clean(d["content"]))
        if tag in self.BLOCK_TAGS and not self.skip:
            self.flush()
        if tag == "title" and not self.skip:
            self.flush()

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self.skip = max(0, self.skip - 1)
            return
        if tag in self.BLOCK_TAGS and not self.skip:
            self.flush()

    def handle_data(self, data):
        if not self.skip:
            self.buf.append(data)


def parse_html(raw: str):
    p = _PageParser()
    try:
        p.feed(raw[:700_000])
        p.close()
    except Exception:
        pass
    p.flush()
    # dedupe blocks, keep order
    seen = set()
    blocks = []
    for b in p.blocks:
        k = b[:180]
        if b and k not in seen and len(b) > 2:
            seen.add(k)
            blocks.append(b)
    desc = p.meta.get("og:description") or p.meta.get("description") or p.meta.get("twitter:description") or ""
    return desc, blocks


def _fetch_jina(url: str):
    """Fallback reader for pages that return 401/403 directly."""
    req = urllib.request.Request("https://r.jina.ai/" + url, headers={
        "User-Agent": UA_BROWSER, "Accept": "text/plain",
    })
    with urllib.request.urlopen(req, timeout=14) as r:
        raw = r.read(700_000).decode("utf-8", errors="ignore")
    if "requiring CAPTCHA" in raw[:600] or len(raw) < 350:
        return "", []
    content = raw.split("Markdown Content:", 1)[-1]
    content = re.sub(r"!?\[([^\]]*)\]\([^)]+\)", r"\1", content)
    content = re.sub(r"(?m)^#{1,6}\s*", "", content)
    blocks = []
    seen = set()
    for ln in content.splitlines():
        ln = clean(ln)
        if len(ln) < 3 or ln[:160] in seen:
            continue
        seen.add(ln[:160])
        if len(ln) > 1200:
            for s in split_sentences(ln):
                blocks.append(s)
        else:
            blocks.append(ln)
    desc = ""
    for b in blocks[:12]:
        if 40 <= len(b) <= 420 and re.search(r"(?i)\b(?:acquir|buy|merg|stake|deal|takeover|purchase|company|agreement)\b", b):
            desc = b
            break
    return desc, blocks[:120]


def fetch_page(url: str, allow_jina: bool = True):
    ua = UA_SEC if "sec.gov" in url else UA_BROWSER
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        })
        with urllib.request.urlopen(req, timeout=12) as r:
            ct = (r.headers.get("Content-Type") or "").lower()
            if "pdf" in ct or "image" in ct or "video" in ct:
                return "", [], False
            raw = r.read(700_000)
            desc, blocks = parse_html(raw.decode("utf-8", errors="ignore"))
            if blocks or desc:
                return desc, blocks, False
    except Exception:
        pass
    if allow_jina and "sec.gov" not in url:
        try:
            desc, blocks = _fetch_jina(url)
            if blocks or desc:
                return desc, blocks, True
        except Exception:
            pass
    return "", [], False


def split_sentences(text: str):
    text = clean(text)
    abbr_re = re.compile(
        r"(?i)\b(?:U\.S|U\.K|E\.U|Inc|Corp|Ltd|Co|Jr|Sr|Mr|Mrs|Ms|Dr|St|No|"
        r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\."
    )
    protected = abbr_re.sub(lambda m: m.group(0).replace(".", "\uE000"), text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])", protected)
    out = []
    for s in parts:
        s = clean(s.replace("\uE000", ".")).strip(" \"'“”•●").strip()
        if 35 <= len(s) <= 420 and not re.match(r"(?i)^(?:forward[- ]looking|this (?:press|news) release|about dealproof|caption|image)", s):
            out.append(s)
    return out


def company_tokens(name: str):
    n = norm(name)
    toks = [w for w in n.split() if len(w) >= 3 and w not in {
        "the", "and", "inc", "corp", "corporation", "company", "co", "plc", "ltd", "limited",
        "llc", "llp", "group", "holdings", "holding", "parent", "unit", "business", "stake",
        "interest", "assets", "asset", "remaining", "global", "international", "capital",
    }]
    if not toks:
        toks = [w for w in n.split() if len(w) >= 3]
    return toks


_WIKI_CACHE = {}
ORG_HINT_RE = re.compile(
    r"(?i)\b(?:company|corporation|firm|airline|bank|producer|manufacturer|provider|developer|operator|"
    r"retailer|group|business|enterprise|organization|organisation|maker|mining|pharmaceutical|"
    r"biotechnology|multinational|subsidiary|brand|holding|plc|inc\.?|corp\.?|ltd\.?|llc|agency|"
    r"service|chain|utility|insurer|investment|fund|aircraft|aerospace|spaceflight|satellite|"
    r"food|delivery|music|media|software|technology|semiconductor)\b"
)


def _wiki_fetch_title(title: str):
    url = "https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA_SEC, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        return None


def _wiki_search_title(name: str):
    try:
        q = urllib.parse.urlencode({"action": "query", "list": "search", "srsearch": name + " company", "format": "json", "srlimit": 1})
        req = urllib.request.Request("https://en.wikipedia.org/w/api.php?" + q, headers={"User-Agent": UA_SEC, "Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        hits = ((d.get("query") or {}).get("search") or [])
        return hits[0].get("title") if hits else ""
    except Exception:
        return ""


def wiki_summary(name: str):
    """Short neutral company background from Wikipedia, only if a real page exists."""
    if not name:
        return None
    key = norm(name)
    if not key:
        return None
    if key in _WIKI_CACHE:
        return _WIKI_CACHE[key]
    if re.search(r"(?i)^(?:two|three|four|five|the|a|an)\b|\b(?:refiner(?:y|ies)|plant|facility|project|system|pipeline|portfolio|assets?|stake|interest|unit|division|operations|restaurant|maker)\b", name):
        _WIKI_CACHE[key] = None
        return None
    raw_title = re.sub(r"\s*\([^)]*\)", "", clean(name)).strip()
    raw_title = re.sub(r"'s$", "", raw_title).strip()
    base_title = re.sub(r"(?i)\s+(?:inc\.?|corp\.?|corporation|ltd\.?|limited|plc|llc|llp|group|holdings?|co\.?|sa|nv|ag)$", "", raw_title).strip() or raw_title
    probe_stop = {"inc", "corp", "corporation", "ltd", "limited", "plc", "llc", "llp", "group", "holdings", "holding", "company", "co", "sa", "nv", "ag", "the", "and", "of", "gmbh"}

    def probe_tokens(s):
        return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) >= 3 and w not in probe_stop}

    def summarize(d, requested):
        if not d or d.get("type") != "standard":
            return None
        # Reject Wikipedia redirects to an unrelated page (e.g. acquired brand -> parent with no name overlap).
        req_toks = probe_tokens(requested)
        ret_toks = set(re.findall(r"[a-z0-9]+", (d.get("title") or "").lower()))
        if req_toks and not (req_toks & ret_toks):
            return None
        extract = clean(d.get("extract") or "")
        short = clean(d.get("description") or "")
        if len(extract) < 40 or not (ORG_HINT_RE.search(short) or ORG_HINT_RE.search(extract[:260])):
            return None
        desc = " ".join(re.split(r"(?<=[.!?])\s+", extract)[:2])[:280].rstrip()
        if desc and not desc.endswith((".", "!", "?")):
            desc += "…"
        page = ((d.get("content_urls") or {}).get("desktop") or {}).get("page") or ""
        country = first_country(short + " " + extract) or ""
        return {"description": desc, "url": page, "country": country}

    alias = WIKI_ALIASES.get(key) or WIKI_ALIASES.get(norm(raw_title)) or WIKI_ALIASES.get(norm(base_title))
    candidates = []
    for c in (alias, raw_title, base_title):
        if c and c not in candidates:
            candidates.append(c)
    result = None
    for cand in candidates:
        result = summarize(_wiki_fetch_title(cand), cand)
        if result:
            break
    _WIKI_CACHE[key] = result
    return result


def extract_party_description(name: str, about_blocks, paragraphs, meta_desc: str):
    if not name:
        return ""
    toks = company_tokens(name)
    if not toks:
        return ""

    def tidy_desc(t):
        t = clean(t)
        t = re.sub(r"(?i)^about\s+[^.:]{1,80}[.:]\s*", "", t)
        t = re.split(r"(?i)\s+(?:technical disclosure|forward[- ]looking statements?|about the compan|media contact|investor contact|no offer or solicitation)\b", t)[0].strip()
        return t

    # 1) Explicit "About X" paragraphs
    for about_name, text in about_blocks:
        an = norm(about_name)
        if any(t in an for t in toks) or (len(toks) > 1 and sum(1 for t in toks if t in an) >= 2):
            t = tidy_desc(text)
            if 35 <= len(t) <= 700:
                return t[:620].rstrip() + ("…" if len(t) > 620 else "")
    # 2) First descriptive paragraph whose *sentence* mentions the company
    def_words = re.compile(r"(?i)\b(?:is a|is an|is the|provides|offers|develops|manufactures|operates|owns|speciali[sz]es|supplies|makes|builds|produces|runs|sells|delivers|designs|distributes|is headquartered|is based|was founded)\b")
    for p in paragraphs[:120]:
        for s in split_sentences(p):
            if not any(t in norm(s) for t in toks):
                continue
            if def_words.search(s) and not re.search(r"(?i)\b(?:acquir|merger|takeover|stake|bid|offer)\b", s[:140]):
                if len(s) >= 45:
                    return tidy_desc(s)[:620]
    # 3) Meta description: "Name, a ..." appositive or definition sentence
    if meta_desc and any(t in norm(meta_desc) for t in toks):
        m = re.search(r"(?i)(?:^|[.,]\s*)" + re.escape(name) + r"\s*,?\s*(?:is\s+)?(?:a|an|the)\s+[^.]{15,260}", meta_desc)
        if m:
            return tidy_desc(m.group(0)).lstrip("., ") + "."
        for s in split_sentences(meta_desc):
            if any(t in norm(s) for t in toks) and def_words.search(s) and not re.search(r"(?i)\b(?:acquir|merger|takeover)\b", s[:100]):
                return tidy_desc(s)[:620]
    return ""


def build_about_blocks(blocks):
    out = []
    for i, b in enumerate(blocks):
        m = re.match(r"(?i)^about\s+(.{2,80}?)(?:[.:])?$", b)
        if m and len(b) < 110:
            extra = " ".join(blocks[i + 1:i + 3])
            if len(extra) > 35:
                out.append((clean(m.group(1)), clean(extra)))
        elif re.match(r"(?i)^about\s+[A-Z]", b) and len(b) > 110:
            m2 = re.match(r"(?i)^about\s+([^.:]{2,70})[.:]\s*(.+)$", b)
            if m2:
                out.append((clean(m2.group(1)), clean(m2.group(2))))
    return out[:12]


def geo_near_parties(blocks, names):
    toks = []
    for n in names:
        toks.extend(company_tokens(n or ""))
    toks = {t for t in toks if len(t) >= 3}
    if not toks:
        return []
    found = []
    for b in blocks[:70]:
        low = norm(b)
        if not any(t in low for t in toks):
            continue
        for c in detect_countries(b):
            if c not in found:
                found.append(c)
        if len(found) >= 4:
            break
    return found


def _pick_quotes(sentences, patterns, limit=2):
    rx = re.compile(patterns, re.I)
    out = []
    seen = set()
    for s in sentences:
        if rx.search(s):
            k = norm(s)[:120]
            if k in seen:
                continue
            seen.add(k)
            # skip boilerplate / forward-looking / promotional fluff
            if re.search(r"(?i)^(?:forward[- ]looking|this press release|for more information|investor relations|media contact|about dealproof|risks? and uncertainties|certain statements)", s):
                continue
            out.append(s)
            if len(out) >= limit:
                break
    return out


def enrich_deal(deal: dict) -> dict:
    title = clean_deal_title(deal.get("title") or "")
    sources = deal.get("sources") or []
    titles_text = " ".join([title] + [clean(s.get("title") or "") for s in sources[:4]])
    parties = parse_parties(title)
    if not parties["buyer"] and not parties["target"]:
        for s in sources[:3]:
            p = parse_parties(s.get("title") or "")
            if p["buyer"] or p["target"]:
                parties = p
                break
    buyer = parties["buyer"]
    target = parties["target"]

    # Fetch up to 4 linked pages, official/primary first.
    ordered = sorted(sources, key=lambda s: (0 if s.get("tier") == "official" else 1, 0 if s.get("url") == deal.get("primary_url") else 1))
    pages = []
    tried_jina = False
    for s in ordered[:4]:
        url = s.get("url") or ""
        if not url:
            continue
        try:
            desc, blocks, via_jina = fetch_page(url, allow_jina=(not pages and not tried_jina))
        except Exception:
            continue
        if via_jina:
            tried_jina = True
        cblocks = details_mod.content_blocks(blocks)
        if not desc and len(cblocks) < 2:
            continue
        pages.append({"source": s.get("name") or s.get("domain") or "Source", "url": url, "desc": clean(desc), "blocks": cblocks,
                      "official": s.get("tier") == "official"})
        # enough material once we have an official page plus one more, or 2 rich pages
        if len(pages) >= 3 and any(p["official"] for p in pages):
            break
        if len(pages) >= 2 and sum(1 for p in pages if len(p["blocks"]) >= 5) >= 2:
            break

    # If the headline did not name both sides, look for a clear "A to be acquired by B"
    # or "A's acquisition of B" line in the fetched filing/release (still quoted, not guessed).
    if not buyer or not target:
        for p in pages:
            for b in p["blocks"][:40]:
                m = re.match(r"(?i)^(.{2,80}?)\s+to be acquired by\s+(.{2,80}?)(?:\s+for\s+.*)?$", b)
                if m and not buyer:
                    target = target or _trim_target(m.group(1))
                    buyer = _trim_buyer(m.group(2))
                    break
                m = re.match(r"(?i)^(.{2,80}?)'s\s+acquisition of\s+(.{2,80}?)(?:\s+for\s+.*)?$", b)
                if m and not buyer:
                    buyer = _trim_buyer(m.group(1))
                    target = target or _trim_target(m.group(2))
                    break
            if buyer and target:
                break
    if not buyer or not target:
        cb_pool = [b for p in pages for b in p["blocks"][:120]]
        nb, nt = details_mod.guess_missing_parties(cb_pool, buyer, target)
        buyer = buyer or nb
        target = target or nt
    buyer = clean(buyer).strip(' "\'“”')
    target = clean(target).strip(' "\'“”')

    party_toks = company_tokens(buyer or "") + company_tokens(target or "")

    # Overview: a clean page description that actually mentions the deal or a party.
    def relevant_desc(d):
        if not d or len(d) < 40 or len(d) > 420:
            return False
        low = norm(d)
        if re.search(r"(?i)^(?:the latest company information|detailed price information|find the latest|access denied|page not found|subscribe|sign in|enable javascript|read more|stock quote)", d):
            return False
        return bool(re.search(r"(?i)\b(?:acquir|buy|bought|merg|stake|deal|takeover|offer|purchase|invest|combine|sale|sells|sold)\b", d)
                    or any(t in low for t in party_toks))

    overview = ""
    overview_source = ""
    for p in pages:
        if relevant_desc(p["desc"]):
            overview = p["desc"][:420]
            overview_source = p["source"]
            break
    if not overview:
        for p in pages:
            for b in p["blocks"][:120]:
                if 55 <= len(b) <= 420 and not re.search(r"(?i)^(?:about\s|forward[- ]looking|this press release|media contact|investor contact)", b):
                    low = b.lower()
                    if re.search(r"(?i)\b(?:acquir|buy|merg|stake|deal|takeover|purchase)\b", b) and (not party_toks or any(t in low for t in party_toks)):
                        overview = b[:420]
                        overview_source = p["source"]
                        break
            if overview:
                break

    about_blocks = []
    sentences = []
    paragraphs = []
    sidebar_sent_re = re.compile(
        r"(?i)(?:\b(?:ET|EST|EDT|AM|PM)\s+\d{1,2}:\d{2}|"
        r"\bshares? (?:spike|surge|jump|fall|slide|rise|drop)\b|"
        r"\bstock (?:rises|falls|surges|drops)\b|\bfiles? RHP\b|\bIPO of\b|"
        r"\bQ[1-4] (?:profit|outlook)\b|\bto (?:discuss|present at)\b|"
        r"\bconference call\b|\bappoints?\b|\bdeclares? dividend\b|"
        r"\bwins? (?:contract|award)\b)"
    )
    party_probe = [t for t in party_toks if len(t) >= 3]

    def keep_sentence(s, is_official):
        if sidebar_sent_re.search(s):
            return False
        if is_official:
            return True
        low = norm(s)
        if any(t in low for t in party_probe):
            return True
        if re.search(
            r"(?i)\b(?:the deal|the transaction|the acquisition|the merger|the company|the buyer|"
            r"the seller|purchase price|per share|shareholders|stockholders|regulatory approval|"
            r"closing|financing|stake|offer price|tender offer)\b", s
        ):
            if re.search(
                r"(?i)\b(?:expands?|acquires?|buys?|launches?|partners?|files?|joins?|reports?)\b.{0,80}"
                r"\b(?:deal|acquisition|partnership|outlook|profit|shares)\b", s
            ):
                return False
            return True
        return False

    seen_sents = set()
    for p in pages:
        ab = build_about_blocks(p["blocks"])
        about_blocks.extend([(n, t, p["source"]) for n, t in ab])
        paragraphs.extend(p["blocks"][:140])
        for b in p["blocks"][:140]:
            for s in split_sentences(b):
                if not keep_sentence(s, p["official"]):
                    continue
                k = norm(s)[:120]
                if k in seen_sents:
                    continue
                seen_sents.add(k)
                sentences.append(s)
    # cap sentence list and drop headline copies so quotes add real detail
    sentences = sentences[:320]
    title_norms = {norm(title)} | {norm(s.get("title") or "") for s in sources}
    title_norms.discard("")

    def _not_headline(s):
        ns = norm(s)
        if len(ns) < 12:
            return True
        for tn in title_norms:
            if ns == tn:
                return False
            a, b = ns[:75], tn[:75]
            if len(a) >= 35 and (a in tn or b in ns):
                return False
        return True

    sentences = [s for s in sentences if _not_headline(s)]

    # Company descriptions (verbatim from source text; Wikipedia fallback when empty)
    buyer_desc = extract_party_description(buyer, [(n, t) for n, t, _ in about_blocks], paragraphs, overview)
    target_desc = extract_party_description(target, [(n, t) for n, t, _ in about_blocks], paragraphs, overview)

    def desc_valid(dsc):
        if not dsc:
            return False
        nd = norm(dsc)
        for tn in title_norms:
            if nd[:60] == tn[:60]:
                return False
        if re.match(r"(?i)^(?:broader choice|the combined company|combined company|as part of|this (?:acquisition|transaction)|under the terms|the transaction|together,)", dsc):
            return False
        return bool(re.search(r"(?i)\b(?:is a|is an|is the|are a|develops|manufactures|provides|operates|produces|supplies|offers|speciali[sz]es|headquartered|based in|company|corporation|firm|group|brand|maker|producer|provider|operator|retailer|chain|network|holding|platform)\b", dsc[:400]))

    if not desc_valid(buyer_desc):
        buyer_desc = ""
    if not desc_valid(target_desc) or (buyer_desc and target_desc and norm(buyer_desc)[:80] == norm(target_desc)[:80]):
        target_desc = ""
    buyer_desc_source, buyer_desc_url = ("", "")
    target_desc_source, target_desc_url = ("", "")
    if buyer_desc:
        buyer_desc_source = "Linked sources"
    elif buyer:
        w = wiki_summary(buyer)
        if w:
            buyer_desc, buyer_desc_url, buyer_desc_source = w["description"], w["url"], "Wikipedia"
    if target_desc:
        target_desc_source = "Linked sources"
    elif target:
        w = wiki_summary(target)
        if w:
            target_desc, target_desc_url, target_desc_source = w["description"], w["url"], "Wikipedia"
    all_blocks = [b for p in pages for b in p["blocks"]]

    def party_country(name, desc):
        if desc:
            for pat in (r"(?i)(?:based|headquartered|founded)\s+in\s+([^.;]{2,70})",
                        r"(?i)\b([A-Z][a-z]+(?:[- ][A-Z][a-z]+)?)\s+(?:company|firm|producer|manufacturer|lender|bank|group)\b"):
                m = re.search(pat, desc)
                if m:
                    c = detect_countries(m.group(1))
                    if c:
                        return c[0]
            c = first_country(desc[:600])
            if c:
                return c
        toks = company_tokens(name)
        if not toks:
            return ""
        for text in (title, overview):
            low = text.lower()
            for tok in toks:
                idx = low.find(tok)
                if idx >= 0:
                    window = text[max(0, idx - 50): idx + len(tok) + 10]
                    c = first_country(window)
                    if c:
                        return c
        return ""

    buyer_country = party_country(buyer, buyer_desc)
    target_country = party_country(target, target_desc)
    if not buyer_country and buyer:
        w = wiki_summary(buyer)
        if w and w.get("country"):
            buyer_country = w["country"]
    if not target_country and target:
        w = wiki_summary(target)
        if w and w.get("country"):
            target_country = w["country"]

    countries = []
    for c in (buyer_country, target_country):
        if c and c not in countries:
            countries.append(c)
    if len(countries) < 2:
        for c in detect_countries(" ".join([titles_text, overview])):
            if c and c not in countries and c != "Global / not stated":
                countries.append(c)
                if len(countries) >= 2:
                    break
    if not countries:
        countries = ["Global / not stated"]

    name_corpus = " ".join([title, buyer, target])
    sectors = detect_sectors(name_corpus)[:2]
    if not sectors:
        sectors = detect_sectors(" ".join([title, buyer_desc, target_desc]))[:1]
    if not sectors:
        sectors = detect_sectors(titles_text + " " + overview)[:1]
    if not sectors:
        sectors = ["Other / not stated"]

    # Quoted money and stake (headline figures first; page overview only if needed)
    figures = [clean(f) for f in (deal.get("figures") or []) if clean(f)]
    if not figures and overview:
        for m in MONEY_RE.finditer(overview):
            f = clean(m.group(0))
            if not f or re.match(r"^\D*0\.\d+$", f):
                continue
            if m.end() >= len(overview) - 1:
                continue  # overview was truncated mid-number
            if not any(norm(f) == norm(x) for x in figures):
                figures.append(f)
            if len(figures) >= 3:
                break
    stake = extract_stake(" ".join([title, overview]))
    if not stake:
        for s in sentences[:60]:
            if not re.search(r"(?i)\b(?:acquire|acquiring|acquisition|stake|interest|merger agreement|definitive agreement|purchase)\b", s):
                continue
            if re.search(r"(?i)100%\s+interest\s+in\s+(?:three|two|its|the|a|an|\d+)\b.*\b(?:mines?|projects?|properties|facilities)\b", s):
                continue
            st = extract_stake(s)
            if st:
                stake = st
                break

    status = deal.get("status") or "announced"
    kind = deal.get("kind") or "Deal"

    def src_for(sentence):
        for p in pages:
            for b in p["blocks"]:
                if sentence in b:
                    return p["source"], p["url"]
        return (sources[0].get("name") if sources else "Source"), (sources[0].get("url") if sources else "")

    def quote_objs(rows):
        out = []
        for s in rows:
            sn, su = src_for(s)
            out.append({"text": clean(s), "source": sn, "url": su})
        return out

    # Structured numbers + key source quotes. Numbers are extracted first so
    # quote sections avoid repeating the exact same sentences.
    number_rows, used_number_keys = details_mod.extract_numbers(sentences, figures, stake, status=status)
    numbers_q = []
    for nr in number_rows:
        q = clean(nr.get("quote") or "")
        if q:
            sn, su = src_for(q)
        else:
            sn, su = (sources[0].get("name") if sources else "Source"), (sources[0].get("url") if sources else "")
        numbers_q.append({
            "label": nr["label"], "value": nr["value"], "quote": q,
            "source": sn, "url": su, "computed": bool(nr.get("computed")),
            "note": nr.get("note") or "",
        })

    used_all = set(used_number_keys or set())

    def pick_fresh(patterns, limit):
        rx = re.compile(patterns, re.I)
        out = []
        for s in sentences:
            k = details_mod._dedupe_key(s)
            if k in used_all:
                continue
            if not rx.search(s):
                continue
            if re.search(r"(?i)^(?:forward[- ]looking|this press release|for more information|investor relations|media contact|about dealproof|risks? and uncertainties|certain statements)", s):
                continue
            if re.match(r"^[(\[]", s) or not re.match(r"^[A-Z0-9\"“]", s):
                continue
            if re.match(r"^\d{1,2},\s+20\d\d\b", s):
                continue
            out.append(s)
            used_all.add(k)
            if len(out) >= limit:
                break
        return out

    # Key source sentences, preferring official pages (sentences came from official first via `ordered`)
    terms = pick_fresh(r"\b(?:definitive agreement|merger agreement|plan of arrangement|arrangement agreement|share purchase agreement|purchase agreement|all[- ]cash|all[- ]stock|cash consideration|stock consideration|per share|enterprise value|equity value|purchase price|consideration|tender offer|exchange ratio|stake|ownership|lock-?up|earn-?out|go-?shop|will acquire|agreed to acquire|to acquire)\b", 4)
    rationale = pick_fresh(r"\b(?:accelerat|expand|strengthen|complement|transform|position|enhanc|strateg|scale|synerg|deepen|broaden|platform|leading|growth|creat\w* a|combined company|complementary|world-class|best-in-class|milestone|opportunit|market|customer|innovat|value creation)\w*", 4)
    next_steps = pick_fresh(r"\b(?:expected to (?:close|complete)|anticipated to (?:close|complete)|anticipates? (?:closing|completion)|subject to|regulatory approv|shareholder|stockholder|antitrust|\bHSR\b|closing is expected|close in (?:the )?(?:first|second|third|fourth)|complete in (?:the )?(?:first|second|third|fourth)|satisfaction of customary|required approvals?|tender offer|shareholder vote|stockholder vote|special meeting|shareholder meeting|stockholder meeting|court approv|closing conditions?)\b", 4)
    extra_detail_sentences = details_mod.extra_details(sentences, used_all, limit=6)

    kind = deal.get("kind") or "Deal"
    b = buyer or ""
    t = target or ""

    if b and t:
        if status == "completed":
            line = f"{b} has completed its acquisition of {t}."
        elif status == "approved":
            line = f"{b}'s proposed deal with {t} has cleared an approval step, but has not closed in these sources."
        elif status == "bid":
            line = f"{b} has made a takeover offer for {t}. It is a bid, not a finished deal."
        elif status == "rejected":
            line = f"{t} has rejected a takeover approach from {b}."
        elif kind == "Merger":
            line = f"{b} and {t} have agreed to merge."
        else:
            line = f"{b} has agreed to acquire {t}."
    elif t:
        line = f"{t} is the company at the centre of this {kind.lower()}."
        if parties.get("role_note"):
            line += f" ({parties['role_note']})"
    elif b:
        line = f"{b} is the buyer in this {kind.lower()}; the other side is not named in the verified headlines."
    else:
        line = f"The verified sources describe this deal as: {title}"

    price_line = ""
    if figures:
        price_line = "Figures quoted in the sources: " + " · ".join(figures[:4]) + "."
    else:
        price_line = "The verified sources do not quote a deal price yet."
    if stake:
        price_line += f" Stake covered: {stake}."

    rationale_q = quote_objs(rationale)
    terms_q = quote_objs(terms)
    next_q = quote_objs(next_steps)
    detail_q = quote_objs(extra_detail_sentences)

    customer_friendly = {
        "what": line,
        "price": price_line,
        "status_plain": STATUS_PLAIN.get(status, ""),
        "kind_plain": (f"This is recorded as {'an' if kind[:1].lower() in 'aeiou' else 'a'} {kind.lower()}." if kind else ""),
    }

    def party_sectors(desc, fallback):
        base = fallback[:2] if fallback and fallback[0] != "Other / not stated" else []
        if desc:
            s = detect_sectors(desc + " " + title)
            if base:
                keep = [x for x in s if x in base]
                if keep:
                    return keep[:2]
                return base
            if s:
                return s[:2]
        return base

    return {
        "acquirer": {
            "name": buyer,
            "role": "Acquirer / buyer",
            "description": buyer_desc,
            "description_source": buyer_desc_source,
            "description_url": buyer_desc_url,
            "country": buyer_country,
            "sectors": party_sectors(buyer_desc, sectors),
        },
        "target": {
            "name": target,
            "role": "Merger partner" if kind == "Merger" else "Target / seller",
            "description": target_desc,
            "description_source": target_desc_source,
            "description_url": target_desc_url,
            "country": target_country,
            "sectors": party_sectors(target_desc, sectors),
        },
        "countries": countries,
        "sectors": sectors,
        "brief": {
            "plain": customer_friendly,
            "overview": overview,
            "overview_source": overview_source,
            "stake": stake,
            "numbers": numbers_q,
            "terms": terms_q,
            "rationale": rationale_q,
            "next_steps": next_q,
            "details": detail_q,
            "pages_read": [{"source": p["source"], "url": p["url"]} for p in pages],
        },
    }


def fallback_enrich(deal: dict) -> dict:
    title = clean_deal_title(deal.get("title") or "")
    parties = parse_parties(title)
    buyer = parties.get("buyer") or ""
    target = parties.get("target") or ""
    titles_text = " ".join([title] + [clean(s.get("title") or "") for s in (deal.get("sources") or [])[:4]])
    countries = detect_countries(titles_text)[:2] or ["Global / not stated"]
    sectors = detect_sectors(titles_text)[:2] or ["Other / not stated"]
    wa = wiki_summary(buyer) if buyer else None
    wt = wiki_summary(target) if target else None
    buyer_desc = (wa or {}).get("description") or ""
    target_desc = (wt or {}).get("description") or ""
    buyer_country = (wa or {}).get("country") or ""
    target_country = (wt or {}).get("country") or ""
    if buyer_country or target_country:
        countries = [c for c in (buyer_country, target_country) if c]
    figures = [clean(f) for f in (deal.get("figures") or []) if clean(f)]
    status = deal.get("status") or "announced"
    kind = deal.get("kind") or "Deal"
    if buyer and target:
        if status == "completed":
            line = f"{buyer} has completed its acquisition of {target}."
        elif status == "bid":
            line = f"{buyer} has made a takeover offer for {target}. It is a bid, not a finished deal."
        elif status == "rejected":
            line = f"{target} has rejected a takeover approach from {buyer}."
        elif status == "approved":
            line = f"{buyer}'s proposed deal with {target} has cleared an approval step, but has not closed in these sources."
        else:
            line = f"{buyer} has agreed to acquire {target}."
    elif target:
        line = f"{target} is the company at the centre of this {kind.lower()}."
    elif buyer:
        line = f"{buyer} is the buyer in this {kind.lower()}; the other side is not named in the verified headlines."
    else:
        line = f"The verified sources describe this deal as: {title}"
    price_line = "Figures quoted in the sources: " + " · ".join(figures[:4]) + "." if figures else "The verified sources do not quote a deal price yet."
    return {
        "acquirer": {"name": buyer, "role": "Acquirer / buyer", "description": buyer_desc, "description_source": "Wikipedia" if buyer_desc else "", "description_url": (wa or {}).get("url") or "", "country": buyer_country, "sectors": []},
        "target": {"name": target, "role": "Merger partner" if kind == "Merger" else "Target / seller", "description": target_desc, "description_source": "Wikipedia" if target_desc else "", "description_url": (wt or {}).get("url") or "", "country": target_country, "sectors": []},
        "countries": countries,
        "sectors": sectors,
        "brief": {
            "plain": {
                "what": line, "price": price_line,
                "status_plain": STATUS_PLAIN.get(status, ""),
                "kind_plain": f"This is recorded as a {kind.lower()}." if kind else "",
            },
            "overview": "", "overview_source": "", "stake": "",
            "numbers": [],
            "terms": [], "rationale": [], "next_steps": [], "details": [], "pages_read": [],
        },
    }


def load_cache(path):
    if not path:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("version") != VERSION:
            return {}
        return d.get("deals") or {}
    except Exception:
        return {}


def save_cache(path, deals_cache):
    if not path:
        return
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps({"version": VERSION, "deals": deals_cache}, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def enrich_payload(payload: dict, cache_path=None, force: bool = False, workers: int = 6):
    """Enrich every deal in payload with party details, geo/sector tags and a brief."""
    deals = payload.get("deals") or []
    cache = load_cache(cache_path)
    todo = []
    for d in deals:
        entry = None if force else cache.get(d.get("id"))
        if entry and entry.get("_v") == VERSION:
            for k in ("acquirer", "target", "countries", "sectors", "brief"):
                d[k] = entry.get(k)
        else:
            todo.append(d)

    if todo:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(enrich_deal, d): d for d in todo}
            for fut in as_completed(futs):
                d = futs[fut]
                try:
                    res = fut.result()
                except Exception as e:
                    res = fallback_enrich(d)
                    res["enrich_error"] = str(e)[:120]
                for k, v in res.items():
                    d[k] = v
                cache[d.get("id")] = dict(res, _v=VERSION)
    if cache_path:
        keep_ids = {d.get("id") for d in deals}
        # keep a bit of recent cache around for deals that rotate out, newest ids first by insertion
        if len(cache) > 800:
            for k in list(cache.keys()):
                if k not in keep_ids and len(cache) > 600:
                    cache.pop(k, None)
        save_cache(cache_path, cache)
    return payload
