#!/usr/bin/env python3
"""Detail + number extraction for DealProof briefings.

Every row produced here is either copied from a linked source sentence or is an
explicitly labelled calculation from two quoted numbers (for example the
implied value for 100% of a company when the sources quote a price for a
partial stake). Nothing is converted between currencies or guessed.
"""
from __future__ import annotations

import html
import re


def clean(s: str) -> str:
    s = html.unescape(s or "")
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2014", " - ").replace("\u2013", " - ").replace("\xa0", " ").replace("\xad", "")
    return re.sub(r"\s+", " ", s).strip()


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", clean(s).lower()).strip()


NAV_NOISE_RE = re.compile(
    r"(?i)^(?:accessibility statement|skip to|skip navigation|sign in|log in|create account|"
    r"subscribe|newsletter|menu|home\b|search|share\b|follow us|privacy policy|terms of use|"
    r"cookie|accept all|manage consent|advertisement|related articles|more from|read more|"
    r"contact us|about us|investor relations|media contact|email alerts|site ?map|back to top|"
    r"copyright|all rights reserved|enable javascript|please enable cookies|browser not supported|"
    r"terms & conditions|terms and conditions|do not sell|your privacy choices)"
)
BOILER_RE = re.compile(
    r"(?i)\b(?:forward[- ]looking statements?|forward[- ]looking information|safe harbor|"
    r"material factors or assumptions|no obligation to (?:update|revise)|"
    r"undertakes? no obligation|conference call|webcast|dial[- ]in|replay|"
    r"investor relations contact|media contact|email alerts|share repurchase program|"
    r"this (?:press|news) release (?:contains|includes)|not an offer to sell|"
    r"no offer or solicitation|participate in this solicitation)\b"
)
MONEY_RE = re.compile(
    r"(?:(?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥]|(?<![A-Za-z])Rs\.?)\s?\d[\d,]*(?:\.\d+)?"
    r"(?:\s?[- ]?\s?(?:billion|bn|million|mn|trillion|tn|crore|cr|lakh|m|b))?",
    re.I,
)
TIMEFRAME_RE = re.compile(
    r"(?i)(?:(?:first|second|third|fourth)\s+quarter(?:\s+of)?(?:\s+(?:calendar\s+)?year)?[\s,]*20\d\d|"
    r"Q[1-4][\s,]*(?:of\s+)?20\d\d|(?:first|second)\s+half(?:\s+of)?(?:\s+(?:calendar\s+)?year)?[\s,]*20\d\d|"
    r"H[12][\s,]*20\d\d|"
    r"(?:early|mid|late)[\s-]20\d\d|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?(?:,\s*|\s+)20\d\d)"
)
UNITS = {
    "trillion": 1e12, "tn": 1e12, "t": 1e12,
    "billion": 1e9, "bn": 1e9, "b": 1e9,
    "million": 1e6, "mn": 1e6, "m": 1e6,
    "crore": 1e7, "cr": 1e7,
    "lakh": 1e5,
}


def content_blocks(blocks):
    """Strip navigation, cookie and footer chrome from parsed page blocks."""
    out = []
    seen = set()
    for b in blocks or []:
        b = clean(b)
        if not b:
            continue
        if len(b) < 25 and not re.match(r"(?i)^about\s+", b):
            continue
        if re.search(r"(?i)\b(?:accessibility statement|skip navigation|skip to main content|enable javascript and cookies)\b", b):
            continue
        if len(b) < 260 and re.search(
            r"(?i)(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2},\s+20\d\d\s+\d{1,2}:\d{2}\s*(?:AM|PM)?\s*(?:ET|EST|EDT|GMT|UTC)?", b
        ):
            continue
        if NAV_NOISE_RE.search(b) and len(b) < 220:
            continue
        if len(b) < 100 and not re.search(r"[.!?;:]", b):
            words = b.split()
            small = {"and", "of", "the", "for", "in", "on", "&", "to", "a", "an", "overview"}
            if 2 <= len(words) <= 9 and all(
                re.match(r"^[A-Z][A-Za-z&.'-]*$", w) or w.lower() in small for w in words
            ):
                continue
        k = b[:180]
        if k in seen:
            continue
        seen.add(k)
        out.append(b)
    return out


def parse_money(tok):
    t = clean(tok or "")
    m = re.match(
        r"(?i)^((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥]|Rs\.?)\s*([\d,.]+)"
        r"\s*(trillion|tn|billion|bn|million|mn|crore|cr|lakh|m|b|t)?",
        t,
    )
    if not m:
        return None
    prefix, num, unit = m.group(1), m.group(2), (m.group(3) or "").lower()
    try:
        amount = float(num.replace(",", ""))
    except Exception:
        return None
    return amount * UNITS.get(unit, 1), prefix, unit


def fmt_money(amount, prefix):
    if amount >= 1e12:
        v, unit = amount / 1e12, "trillion"
    elif amount >= 1e9:
        v, unit = amount / 1e9, "billion"
    elif amount >= 1e6:
        v, unit = amount / 1e6, "million"
    else:
        v, unit = amount, ""
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{prefix}{s}" + (f" {unit}" if unit else "")


def implied_full_value(stake, price_tok):
    sm = re.search(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent)", stake or "", re.I)
    pm = parse_money(price_tok)
    if not sm or not pm:
        return None
    pct = float(sm.group(1))
    total, prefix, _unit = pm
    if pct <= 0 or pct >= 99.5 or pct > 100 or total <= 0:
        return None
    if prefix.lower() in ("rs.", "rs"):
        return None
    return fmt_money(total / pct * 100.0, prefix)


def _first_money(text):
    m = MONEY_RE.search(text or "")
    return clean(m.group(0)) if m else ""


def _main_clause(sentence):
    return re.split(r"(?i)\b(?:consisting of|comprising|including|made up of|of which|payable|"
                    r"funded (?:by|through|with)|to be funded|through a combination)\b", sentence)[0]


def _dedupe_key(v):
    return norm(v or "")[:140]


def _same_money(a, b):
    if _dedupe_key(a) == _dedupe_key(b):
        return True
    pa, pb = parse_money(a), parse_money(b)
    if pa and pb and abs(pa[0] - pb[0]) <= max(1.0, pa[0] * 0.005) and pa[1].lower() == pb[1].lower():
        return True
    return False


def _add(rows, seen, label, value, quote, computed=False, note=""):
    value = clean(value or "")
    quote = clean(quote or "")
    if not value and not quote:
        return False
    key = (label, _dedupe_key(value), _dedupe_key(quote))
    if key in seen:
        return False
    # Avoid duplicate label + same value from another sentence when the quote adds nothing new.
    for r in rows:
        if r.get("label") == label and _dedupe_key(r.get("value")) == _dedupe_key(value) and (not quote or not r.get("quote")):
            return False
    seen.add(key)
    rows.append({"label": label, "value": value, "quote": quote,
                 "computed": bool(computed), "note": note})
    return True


def _extract_value_sentence(s):
    main = _main_clause(s)
    toks = [clean(x) for x in MONEY_RE.findall(main)]
    # Ignore per-share amounts when picking the headline consideration.
    filtered = []
    for t in toks:
        idx = main.find(t)
        tail = main[idx + len(t): idx + len(t) + 36].lower()
        if re.match(r"\s*(?:per|a)\s+(?:[a-z]+\s+){0,2}share", tail):
            continue
        filtered.append(t)
    if not filtered:
        return ""
    return filtered[0]


def extract_numbers(sentences, figures, stake, status="announced"):
    """Pull labelled numbers out of source sentences, preserving each quote."""
    rows = []
    seen = set()
    used = set()

    def mark(s):
        used.add(_dedupe_key(s))

    # Headline figures first, so a figure quoted in the verified headlines is never missed.
    for f in (figures or [])[:3]:
        f = clean(f)
        if f and not re.search(r"(?i)per\s+share|%\s*$", f):
            _add(rows, seen, "Figure quoted in headlines", f, "")

    got_price = any(r["label"] in ("Purchase price", "Deal value", "Transaction value") for r in rows)
    got_ps = any(r["label"] == "Per share" for r in rows)
    got_prem = False
    got_ratio = False
    got_consid = False
    got_close = False
    got_stake = False
    got_fin = False
    got_adv = False
    got_appr = False
    got_lock = False
    got_earnout = False
    got_fee = False
    got_goshop = False
    counts = {}

    for s in sentences:
        if not s or BOILER_RE.search(s):
            continue
        if re.search(r"(?i)\b(?:simply wall st|zacks|analyst|price target|stock rating|buy rating|stock move)\b", s):
            continue
        low = s.lower()
        # Purchase price / deal value sentence
        if not got_price and MONEY_RE.search(s) and re.search(
            r"(?i)\b(?:purchase price|deal value|transaction value|enterprise value|equity value|"
            r"aggregate consideration|total consideration|consideration of|valued at|valuing|"
            r"worth approximately|worth about|for approximately|for about)\b", s
        ):
            val = _extract_value_sentence(s)
            if val and not re.match(r"(?i)per\s+share", val):
                label = "Purchase price" if re.search(r"(?i)purchase price", s) else (
                    "Enterprise value" if re.search(r"(?i)enterprise value", s) else (
                        "Equity value" if re.search(r"(?i)equity value", s) else (
                            "Transaction value" if re.search(r"(?i)transaction value|deal value", s) else "Deal value")))
                if _add(rows, seen, label, val, s):
                    got_price = True
                    mark(s)
        # Consideration mix parts (cash / stock) from a deal-terms sentence, never from balance-sheet cash.
        deal_terms_context = bool(re.search(
            r"(?i)\b(?:purchase price|aggregate consideration|total consideration|consideration|"
            r"merger agreement|arrangement agreement|definitive agreement|consisting of|comprising|"
            r"payable|will receive|would receive|shareholders?|stockholders?)\b", s
        ))
        if deal_terms_context and re.search(r"(?i)\bin\s+cash\b|\bcash (?:consideration|component|portion)\b", s) and MONEY_RE.search(s):
            cm = re.search(
                r"(?i)((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+\s*"
                r"(?:billion|bn|million|mn|trillion|tn)?\s+in\s+cash\b", s
            )
            if not cm:
                cm = re.search(
                    r"(?i)\bcash (?:consideration|component|portion)\s+(?:of|equal to|totaling|totalling|amounting to)?\s*"
                    r"(?:approximately\s+)?((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+\s*(?:billion|bn|million|mn|trillion|tn)?", s
                )
            if cm:
                mt = MONEY_RE.search(cm.group(0))
                if mt:
                    tok = clean(mt.group(0))
                    val = _extract_value_sentence(s)
                    if not val or not _same_money(tok, val):
                        if _add(rows, seen, "Cash portion", tok, s):
                            mark(s)
        if deal_terms_context and re.search(r"(?i)\bin\s+(?:[A-Z][\w.&' -]{0,30}\s+)?(?:common\s+)?(?:stock|shares)\b|\b(?:stock|share) consideration\b", s) and MONEY_RE.search(s):
            sm = re.search(
                r"(?i)((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+\s*"
                r"(?:billion|bn|million|mn|trillion|tn)?\s+in\s+(?:[A-Z][\w.&' -]{0,30}\s+)?(?:common\s+)?(?:stock|shares)\b", s
            )
            if not sm:
                sm = re.search(
                    r"(?i)\b(?:stock|share) consideration\s+(?:of|valued at|totaling|totalling)?\s*"
                    r"(?:approximately\s+)?((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+\s*(?:billion|bn|million|mn|trillion|tn)?", s
                )
            if sm:
                mt2 = MONEY_RE.search(sm.group(0))
                if mt2:
                    tok = clean(mt2.group(0))
                    val = _extract_value_sentence(s)
                    if not val or not _same_money(tok, val):
                        if _add(rows, seen, "Stock portion", tok, s):
                            mark(s)
        # Per-share price
        if not got_ps and MONEY_RE.search(s) and re.search(
            r"(?i)(?:per\s+(?:common|ordinary|fully\s+diluted\s+)?share|a\s+share|"
            r"for\s+each\s+(?:common|ordinary|issued\s+and\s+outstanding\s+)?share|"
            r"shareholders?\s+(?:will|would|are expected to|to)\s+receive)", s
        ):
            mt = None
            for rx in (
                r"(?i)((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+\s*(?:per|a)\s+(?:common\s+|ordinary\s+)?share",
                r"(?i)per\s+(?:common\s+|ordinary\s+)?share[^$€£₹\d]{0,45}((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+",
                r"(?i)(?:receive|receives|entitled to|paid)[^$€£₹]{0,55}((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+[^.]{0,35}?(?:per|each)\s+(?:common\s+|ordinary\s+)?share",
                r"(?i)((?:US|U|C|A|S|HK|NZ|R)?\$|[$€£₹¥])\s?[\d,.]+\s+(?:in\s+(?:cash|stock)\s+)?(?:for\s+)?(?:each|per)\s+(?:common\s+|ordinary\s+)?share",
            ):
                mt = re.search(rx, s)
                if mt:
                    break
            if mt:
                mm = MONEY_RE.search(mt.group(0))
                val = clean(mm.group(0)) if mm else clean(mt.group(0))
                pm_parsed = parse_money(val)
                tail = s[mt.end(): mt.end() + 32].lower()
                tiny_cash_component = bool(pm_parsed and pm_parsed[0] < 1 and ("plus" in low or "in cash for each" in low))
                if tiny_cash_component:
                    if _add(rows, seen, "Cash component per share", val + " per share, in cash", s):
                        mark(s)
                else:
                    if "in cash" in tail or "per share in cash" in low or "in cash for" in tail:
                        val += " per share, in cash"
                    elif "in stock" in tail or "in shares" in tail:
                        val += " per share, in stock"
                    else:
                        val += " per share"
                    if _add(rows, seen, "Per share", val, s):
                        got_ps = True
                        mark(s)
        # Premium
        if not got_prem:
            pm = (re.search(r"(?i)(\d{1,3}(?:\.\d+)?)\s?%\s+(?:premium|above|over)", s)
                  or re.search(r"(?i)premium of\s+(?:approximately\s+|about\s+|around\s+)?(\d{1,3}(?:\.\d+)?\s?%)", s)
                  or re.search(r"(?i)(\d{1,3}(?:\.\d+)?\s?%)\s+to\s+(?:the\s+)?(?:unaffected|undisturbed|closing|prior)", s))
            if pm:
                val = pm.group(1).strip()
                if not val.endswith("%"):
                    val += "%"
                if _add(rows, seen, "Premium", val, s):
                    got_prem = True
                    mark(s)
        # Exchange ratio
        if not got_ratio:
            ratio_ctx = bool(re.search(
                r"(?i)(?:shareholders?.*\breceive\b|per\s+(?:common\s+|ordinary\s+)?share|for each\s+.{0,30}share)",
                s,
            ))
            rm = (re.search(r"(?i)exchange ratio of\s+([\d.]+)", s)
                  or re.search(r"(?i)([\d.]+)\s+(?:ordinary\s+|common\s+|new\s+)?shares?\s+(?:of\b|for each|per)\b", s)
                  or re.search(r"(?i)(?:for each|per)\s+(?:[\w.]+\s+){0,2}share[^.]{0,60}?([\d.]+)\s+shares?\b", s)
                  or (re.search(
                      r"(?i)\b(\d+(?:\.\d+)?)\s+(?:of\s+)?(?:a\s+)?(?:[A-Z][\w.&'-]+\s+){0,2}(?:common\s+|ordinary\s+)?shares?\b",
                      s,
                  ) if ratio_ctx else None))
            if rm:
                num = rm.group(1)
                val = (num + " shares") if "." in num or num.isdigit() else num
                if _add(rows, seen, "Exchange ratio", val, s):
                    got_ratio = True
                    mark(s)
        # Consideration type
        if not got_consid and re.search(
            r"(?i)\b(?:all[- ]cash|all[- ]stock|cash and stock|stock[- ]for[- ]stock|"
            r"cash[- ]and[- ]stock|mixed cash|cash consideration|stock consideration|"
            r"combination of cash and stock)\b", s
        ):
            if re.search(r"(?i)all[- ]cash", s):
                val = "All cash"
            elif re.search(r"(?i)all[- ]stock|stock[- ]for[- ]stock", s):
                val = "All stock"
            elif re.search(r"(?i)cash (?:and|&) stock|combination of cash and stock|cash-and-stock", s):
                val = "Cash and stock"
            elif re.search(r"(?i)cash consideration", s) and not re.search(r"(?i)stock consideration", s):
                val = "Cash"
            elif re.search(r"(?i)stock consideration", s) and not re.search(r"(?i)cash consideration", s):
                val = "Stock"
            else:
                val = "Cash and stock"
            if _add(rows, seen, "Consideration", val, s):
                got_consid = True
                mark(s)
        # Stake
        if not got_stake and stake:
            m_st = re.search(r"\d{1,3}(?:\.\d+)?\s?%", stake)
            stake_tok = m_st.group(0) if m_st else (stake.split()[0] if stake.split() else "")
            if stake_tok and re.search(re.escape(stake_tok), s, re.I) and re.search(
                r"(?i)\b(?:stake|interest|equity|shareholding|percent|%)\b", s
            ) and re.search(
                r"(?i)\b(?:acquire|acquisition|merger|purchase|offer|tender|transaction|deal|remaining|will hold|will own)\b", s
            ):
                if _add(rows, seen, "Stake acquired", stake, s):
                    got_stake = True
                    mark(s)
        # Expected close / completion timing
        if not got_close and re.search(
            r"(?i)(?:expected to (?:close|be completed|complete)|anticipated to (?:close|be completed|complete)|"
            r"expects? to (?:close|complete)|closing is (?:expected|anticipated)|"
            r"anticipates? (?:closing|completion)|targeted to close|scheduled to close|"
            r"completion is expected|completed on|closed on)", s
        ):
            tf = TIMEFRAME_RE.search(s)
            if not tf:
                tf = re.search(r"\b20\d\d\b", s)
            is_done = bool(re.search(r"(?i)\b(?:completed on|closed on|has completed|has closed|has successfully completed|successfully closed)\b", s))
            label = "Completion" if is_done else "Expected close"
            if is_done:
                val = clean(tf.group(0)) if tf else "Closed"
            else:
                val = clean(tf.group(0)) if tf else "Timing in source"
            if _add(rows, seen, label, val, s):
                got_close = True
                mark(s)
        # Financing
        if not got_fin and re.search(
            r"(?i)\b(?:committed financing|bridge loan|bridge facility|term loan|credit facility|"
            r"revolving credit|funded (?:with|through|by)|financed (?:with|through|by)|"
            r"cash on hand|debt financing|equity financing|committed debt)\b", s
        ):
            val = "Committed financing" if "committed" in low else "Financing details in quote"
            if _add(rows, seen, "Financing", val, s):
                got_fin = True
                mark(s)
        # Advisers
        if not got_adv and re.search(
            r"(?i)\b(?:financial advis(?:er|or)|legal advis(?:er|or)|legal counsel|exclusive financial|"
            r"acted as (?:financial|legal)|represented by|lead financial advisory)\b", s
        ):
            if _add(rows, seen, "Advisers", "Named in source quote", s):
                got_adv = True
                mark(s)
        # Approvals / conditions
        if not got_appr and re.search(
            r"(?i)\b(?:regulatory approv|antitrust|HSR|CFIUS|shareholder approv|stockholder approv|"
            r"court approv|approval of the|required approvals?|closing conditions?)\b", s
        ):
            bits = []
            if re.search(r"(?i)regulatory|antitrust|HSR|CFIUS", s): bits.append("Regulatory")
            if re.search(r"(?i)shareholder|stockholder", s): bits.append("Shareholder")
            if re.search(r"(?i)court", s): bits.append("Court")
            val = " + ".join(bits) + " approval" if bits else "Approvals / closing conditions"
            if re.search(r"(?i)received|obtained|cleared|approved|all required", s):
                val += " (step cleared)"
            if _dedupe_key(s) not in used and _add(rows, seen, "Approvals", val, s):
                got_appr = True
                mark(s)
        # Lock-up, earn-out, termination fee, go-shop
        if not got_lock:
            lm = re.search(r"(?i)(\d+[- ]?(?:month|year)s?\s+lock[- ]?up|lock[- ]?up period)", s)
            if lm:
                if _add(rows, seen, "Lock-up", clean(lm.group(1)), s):
                    got_lock = True
                    mark(s)
        if not got_earnout and re.search(r"(?i)earn[- ]?out", s):
            val = "Earn-out terms included"
            if _add(rows, seen, "Earn-out", val, s):
                got_earnout = True
                mark(s)
        if not got_fee and re.search(r"(?i)(?:termination fee|break fee|reverse termination fee)", s):
            mt = MONEY_RE.search(s)
            val = clean(mt.group(0)) if mt else "Termination fee in source"
            if _add(rows, seen, "Termination fee", val, s):
                got_fee = True
                mark(s)
        if not got_goshop and re.search(r"(?i)go[- ]shop", s):
            if _add(rows, seen, "Go-shop", "Included", s):
                got_goshop = True
                mark(s)
        # Named financial metrics / footprint figures
        for lab, rx in (
            ("Revenue mentioned", r"(?i)(?:revenue|revenues|net sales)[^.]{0,90}?" + MONEY_RE.pattern),
            ("EBITDA mentioned", r"(?i)EBITDA[^.]{0,90}?" + MONEY_RE.pattern),
            ("Employees mentioned", r"(?i)(?:\d[\d,]*\s+(?:employees|associates|team members|people|staff)|workforce of\s+\d[\d,]*)"),
            ("Footprint mentioned", r"(?i)\b\d[\d,]*\s+(?:manufacturing|production|operating|office|branch)?\s*(?:facilities|plants|offices|locations|branches|properties|hotels|countries)\b"),
            ("Customers mentioned", r"(?i)(?:\d[\d,]*\+?\s+(?:customers|clients|accounts|users)|more than\s+\d[\d,]*\s+customers)"),
        ):
            if counts.get(lab, 0) >= 1:
                continue
            mm = re.search(rx, s)
            if mm:
                snippet = mm.group(0)
                mv = MONEY_RE.search(snippet)
                val = clean(mv.group(0)) if mv else clean(re.search(
                    r"(?i)\d[\d,]*\+?(?:\s+(?:employees|associates|team members|people|staff|"
                    r"facilities|plants|offices|locations|branches|properties|hotels|countries|"
                    r"customers|clients|accounts|users))", snippet
                ).group(0)) if re.search(r"\d[\d,]*", snippet) else ""
                if val and _add(rows, seen, lab, val, s):
                    counts[lab] = counts.get(lab, 0) + 1
                    mark(s)

    # Computed row: implied value for 100% when a partial stake and a price are both quoted.
    # Give headline figures their source sentence as context when the page has it.
    for r in rows:
        if r["label"] == "Figure quoted in headlines" and not r.get("quote"):
            for s in sentences:
                if BOILER_RE.search(s):
                    continue
                toks = MONEY_RE.findall(s)
                if any(_same_money(tok, r["value"]) for tok in toks):
                    r["quote"] = clean(s)
                    break
    price_row = next((r for r in rows if r["label"] in ("Purchase price", "Deal value", "Transaction value", "Equity value", "Enterprise value")), None)
    if price_row:
        rows = [r for r in rows if not (r["label"] == "Figure quoted in headlines" and _same_money(r["value"], price_row["value"]))]
    ps_row = next((r for r in rows if r["label"] == "Per share"), None)
    if ps_row:
        rows = [r for r in rows if not (r["label"] == "Figure quoted in headlines" and _same_money(r["value"], ps_row["value"]))]
    if stake and price_row and re.search(r"\d+(?:\.\d+)?\s*(?:%|percent)", stake, re.I):
        implied = implied_full_value(stake, price_row["value"])
        if implied:
            pct = re.search(r"(\d{1,3}(?:\.\d+)?)", stake).group(1)
            _add(
                rows, seen,
                "Implied value for 100% (calculated)",
                implied,
                "",
                computed=True,
                note=f"DealProof calculation: {price_row['value']} quoted for a {pct}% stake, divided by {pct}% to show 100%.",
            )
    # Put computed rows at the end of the main ordering.
    order = [
        "Figure quoted in headlines", "Purchase price", "Deal value", "Transaction value",
        "Enterprise value", "Equity value", "Cash portion", "Stock portion",
        "Per share", "Premium", "Consideration", "Exchange ratio", "Stake acquired",
        "Expected close", "Completion", "Financing", "Approvals", "Advisers",
        "Lock-up", "Earn-out", "Termination fee", "Go-shop",
        "Revenue mentioned", "EBITDA mentioned", "Employees mentioned",
        "Footprint mentioned", "Customers mentioned",
    ]
    def rank(r):
        if r.get("computed"):
            return (2, 0)
        try:
            return (0, order.index(r["label"]))
        except ValueError:
            return (1, 0)
    rows.sort(key=rank)
    return rows, used


def extra_details(sentences, used_keys, limit=6):
    """Additional fact/quote sentences that carry numbers or concrete details."""
    out = []
    seen = set(used_keys or set())
    fact_re = re.compile(
        r"(?i)(?:\$|€|£|₹|\b\d+(?:\.\d+)?\s?%|\b\d[\d,]*\s+(?:employees|people|stores|hotels|"
        r"facilities|plants|customers|clients|countries|patents|properties|restaurants)\b|"
        r"\bfounded in \d{4}|\bheadquartered\b|\boperates?\b|\bowns?\b|\bportfolio\b|"
        r"\bemployees?\b|\bfacilit(?:y|ies)\b|\bapproval\b|\bagreement\b|\bcompleted\b)"
    )
    for s in sentences:
        if not s or len(s) < 45 or BOILER_RE.search(s):
            continue
        if re.match(r"^[(\[]", s) or not re.match(r"^[A-Z0-9\"“]", s):
            continue
        if re.match(r"^\d{1,2},\s+20\d\d\b", s):
            continue
        if not fact_re.search(s):
            continue
        k = _dedupe_key(s)
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def guess_missing_parties(content_blocks_list, buyer, target):
    """Fill a missing party only from a clear sentence on a fetched source page."""
    b, t = buyer or "", target or ""
    if b and t:
        return b, t
    for block in content_blocks_list[:160]:
        if not b:
            m = re.search(r"(?i)\b([A-Z][\w&.'-]+(?:\s+[A-Z][\w&.'-]+){0,4}?)\s+(?:has|have)\s+"
                          r"(?:announced|agreed|completed|acquired|signed|entered)\b.{0,60}?\b(?:acquisition|acquire|acquired|purchase)\b", block)
            if m and len(m.group(1)) >= 3:
                b = clean(m.group(1))
        if not t:
            m = re.search(r"(?i)\b(?:acquisition|purchase)(?: of)?\s+(?:the\s+)?"
                          r"([A-Z][\w&.'-]+(?:\s+(?:[A-Z0-9][\w&.'-]*|of|the|and|&)){0,6})", block)
            if m:
                cand = clean(m.group(1)).rstrip(",.;:")
                cand = re.split(r"(?i)\s+(?:for|from|by|in|at)\s+", cand)[0].strip()
                if 2 <= len(cand) <= 70 and cand.lower() not in {"the company", "a company", "certain assets"}:
                    t = cand
        if b and t:
            break
    return b, t
