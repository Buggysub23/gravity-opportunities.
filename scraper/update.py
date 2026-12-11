#!/usr/bin/env python3
"""Daily updater for the gravity & cosmology opportunities site.

Reads a fixed list of public sources, keeps items that match the topics,
merges them with data/manual.json (hand-checked entries, never overwritten),
removes duplicates and expired items, and writes data/listings.json.

Standard library only, so GitHub Actions needs no installs.
Run:  python3 scraper/update.py            (from the repository root)
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import format_datetime
from xml.sax.saxutils import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
MANUAL = DATA / "manual.json"
OUT = DATA / "listings.json"
FEED = ROOT / "feed.xml"

UA = "gravity-opportunities-bot/1.0 (GitHub Actions; daily listing refresh)"
TIMEOUT = 40
NO_DEADLINE_KEEP_DAYS = 120  # an item with no deadline and no dates is dropped this long after it was first seen

# ---------------------------------------------------------------- topics
TOPICS = {
    "gw": r"gravitational[- ]wave|\bGWs?\b|LIGO|Virgo|KAGRA|LISA|pulsar timing|PTA\b|Einstein Telescope|\bET (?:Symposium|Workshop|Science|Collaboration Meeting)|Cosmic Explorer|interferomet",
    "tests": r"tests? of (general relativity|GR|gravity)|testing gravity|strong[- ]field|beyond (general relativity|GR)|equivalence principle|ringdown|black[- ]hole spectroscopy|no[- ]hair",
    "waveform": r"waveform|numerical relativity|self[- ]force|post[- ]Newtonian|post[- ]Minkowskian|effective[- ]one[- ]body|\bEOB\b|surrogate|systematics|perturbation theory|scattering amplitudes?|\bSpEC\b|SpECTRE|Einstein Toolkit",
    "early": r"early[- ]universe|inflation|primordial|reheating|baryogenesis|cosmic microwave|\bCMB\b|phase transition|cosmic strings?|big bang|quantum cosmology|pre-?CMB",
    "modgrav": r"modified gravity|alternative (theories of )?gravity|scalar[- ]tensor|f\(R\)|Horndeski|massive gravity|extended gravity|teleparallel|Einstein-Gauss|beyond[- ]GR",
    "bh": r"black[- ]holes?|\bBHs?\b|event horizon|binary black|EMRI|extreme[- ]mass[- ]ratio",
    "dark": r"dark (energy|matter|sector|side)|cosmological constant|\bDESI\b|Euclid|LSST|Rubin|large[- ]scale structure|Hubble tension|cosmological tension|weak lensing|axion|WIMP",
    "nr": r"numerical relativity|Einstein Toolkit|SpECTRE|\bSpEC\b|binary (?:black[- ]hole|neutron[- ]star) simulations?|GRMHD|relativistic (?:magneto)?hydrodynamics|BSSN|moving[- ]puncture",
    "pta": r"pulsar timing|\bPTAs?\b|NANOGrav|\bEPTA\b|\bIPTA\b|InPTA|\bPPTA\b|nano-?hertz",
    "mma": r"multi-?messenger|kilonova|electromagnetic counterparts?|gamma[- ]ray bursts?|\bGRBs?\b|high[- ]energy neutrino|neutrino astronomy|IceCube|time[- ]domain astro",
    "ns": r"neutron stars?|compact (?:objects?|binar(?:y|ies))|binary neutron|\bBNS\b|\bNSBH\b|magnetars?|equation of state of (?:dense|neutron)|dense matter|\bpulsars?\b",
    "collapse": r"gravitational collapse|core[- ]collapse|supernova|critical collapse|stellar collapse|kilonova|neutron[- ]star merger|merger remnant",
}
TOPIC_RE = {k: re.compile(v, re.I) for k, v in TOPICS.items()}
HEP_RE = re.compile(r"particle physics|high[- ]energy physics|\bHEP\b|collider|\bLHC\b|hadron|lepton|\bQCD\b|electroweak|supersymmetr|"
                    r"heavy[- ]ion|nuclear (?:physics|matter)|detectors?\b|flavou?r physics|neutrino physics|users (?:and affiliates )?meeting|"
                    r"accelerator|quantum field theory|\bQFT\b|lattice|statistical mechanics|condensed matter|computing", re.I)
GRAVITY_RE = re.compile(r"gravit|relativ|cosmolog|black[- ]hole|spacetime|einstein|astroparticle", re.I)


def topics_for(text: str) -> list[str]:
    return [k for k, rx in TOPIC_RE.items() if rx.search(text or "")]


# ---------------------------------------------------------------- regions
REGION_BY_COUNTRY = {}
for region, names in {
    "Europe": "Germany France Italy Spain Portugal UK United Kingdom England Scotland Wales Ireland Netherlands Belgium Switzerland Austria Denmark Sweden Norway Finland Iceland Poland Czechia Czech Republic Slovakia Slovenia Hungary Greece Romania Bulgaria Croatia Serbia Estonia Latvia Lithuania Luxembourg Malta Cyprus Ukraine Russia Turkey Montenegro Bosnia Albania Georgia Armenia",
    "Asia": "India China Japan Korea South Korea Taiwan Singapore Hong Kong Israel Iran Pakistan Bangladesh Sri Lanka Nepal Vietnam Thailand Malaysia Indonesia Philippines Saudi Arabia UAE United Arab Emirates Qatar Kazakhstan Uzbekistan Mongolia",
    "North America": "USA US United States Canada Mexico",
    "Latin America": "Brazil Chile Argentina Colombia Peru Uruguay Ecuador Bolivia Venezuela Cuba Costa Rica Guadeloupe Puerto Rico Paraguay",
    "Oceania": "Australia New Zealand",
    "Africa": "South Africa Egypt Morocco Nigeria Kenya Ghana Ethiopia Tunisia Algeria Rwanda Senegal Mauritius Namibia",
}.items():
    # multi-word names first
    for n in re.findall(r"United Kingdom|United States|South Korea|Hong Kong|Sri Lanka|Saudi Arabia|United Arab Emirates|Czech Republic|New Zealand|South Africa|Costa Rica|Puerto Rico|\S+", names):
        REGION_BY_COUNTRY[n.lower()] = region
INSPIRE_REGION = {"Europe": "Europe", "Asia": "Asia", "North America": "North America",
                  "South America": "Latin America", "Australasia": "Oceania", "Africa": "Africa", "Middle East": "Asia"}


def region_for(country: str | None) -> str | None:
    if not country:
        return None
    c = country.strip().lower()
    if c in REGION_BY_COUNTRY:
        return REGION_BY_COUNTRY[c]
    for name, reg in REGION_BY_COUNTRY.items():
        if len(name) > 3 and name in c:
            return reg
    return None


# ---------------------------------------------------------------- dates
MONTHS = {m.lower(): i for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"], 1)}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["sept"] = 9
MON = r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
D = r"(\d{1,2})(?:st|nd|rd|th)?"
Y = r"(20\d\d)"
SEP = r"\s*(?:-|–|—|to|until|till)\s*"

DATE_PATTERNS = [
    (re.compile(Y + r"-(\d{2})-(\d{2})"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(MON + r"\s+" + D + r",?\s+" + Y, re.I), lambda m: (int(m[3]), MONTHS[m[1].lower()[:3]], int(m[2]))),
    (re.compile(D + r"\s+(?:of\s+)?" + MON + r",?\s+" + Y, re.I), lambda m: (int(m[3]), MONTHS[m[2].lower()[:3]], int(m[1]))),
]


def mkdate(y, mo, d):
    try:
        return dt.date(y, mo, d)
    except ValueError:
        return None


def find_dates(text: str):
    """All (position, date) pairs found in text."""
    out = []
    for rx, conv in DATE_PATTERNS:
        for m in rx.finditer(text):
            try:
                y, mo, d = conv(m)
            except (KeyError, ValueError):
                continue
            dd = mkdate(y, mo, d)
            if dd:
                out.append((m.start(), dd))
    return sorted(out, key=lambda t: t[0])


RANGE_PATTERNS = [
    # 21-25 June 2027 / 21 – 25 June, 2027
    (re.compile(D + SEP + D + r"\s+" + MON + r",?\s+" + Y, re.I), lambda m: ((int(m[4]), MONTHS[m[3].lower()[:3]], int(m[1])), (int(m[4]), MONTHS[m[3].lower()[:3]], int(m[2])))),
    # June 21-25, 2027 / June 21-26th 2027
    (re.compile(MON + r"\s+" + D + SEP + D + r",?\s+" + Y, re.I), lambda m: ((int(m[4]), MONTHS[m[1].lower()[:3]], int(m[2])), (int(m[4]), MONTHS[m[1].lower()[:3]], int(m[3])))),
    # 10 May to 18 June 2027 / 10 May - 18 June, 2027
    (re.compile(D + r"\s+" + MON + SEP + D + r"\s+" + MON + r",?\s+" + Y, re.I), lambda m: ((int(m[5]), MONTHS[m[2].lower()[:3]], int(m[1])), (int(m[5]), MONTHS[m[4].lower()[:3]], int(m[3])))),
    # May 10 – June 18, 2027 / January 31 to February 5, 2027
    (re.compile(MON + r"\s+" + D + SEP + MON + r"\s+" + D + r",?\s+" + Y, re.I), lambda m: ((int(m[5]), MONTHS[m[1].lower()[:3]], int(m[2])), (int(m[5]), MONTHS[m[3].lower()[:3]], int(m[4])))),
]


def find_range(text: str):
    best = None
    for rx, conv in RANGE_PATTERNS:
        for m in rx.finditer(text):
            try:
                a, b = conv(m)
            except (KeyError, ValueError):
                continue
            s, e = mkdate(*a), mkdate(*b)
            if s and e and s <= e and (e - s).days < 200:
                if best is None or m.start() < best[0]:
                    best = (m.start(), s, e)
    return (best[1], best[2]) if best else (None, None)


DEADLINE_KW = re.compile(r"deadline|apply (?:by|before|until)|applications? (?:close|closes|are due|is due|must be received|should be (?:sent|submitted))|due (?:by|on)|closes? on|submit[^.]{0,40}by|registration (?:closes|deadline)|abstract[^.]{0,30}(?:deadline|by|until)|no later than|before", re.I)


def find_deadline(text: str):
    dates = find_dates(text)
    if not dates:
        return None
    for m in DEADLINE_KW.finditer(text):
        for pos, d in dates:
            if m.start() - 10 <= pos <= m.end() + 120:
                return d
    return None


def iso(d):
    return d.isoformat() if d else None


def strip_html(s: str) -> str:
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</p>|</li>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    return re.sub(r"[ \t\r\f\v]+", " ", s).strip()


def short(s: str, n: int = 220) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"



# ---------------------------------------------------------------- format, fee, funding, who can apply
CUR = r"(?:EUR|€|USD|US\$|\$|CAD|GBP|£|INR|₹|Rs\.?|CHF|JPY|¥|AUD|NTD|BRL|SEK|DKK|NOK|PLN|CZK)"
FEE_RE = re.compile(r"[^.]{0,80}\b(?:registration|conference|participation|school|workshop)?\s*fees?\b[^.]{0,120}", re.I)
AMOUNT_RE = re.compile(CUR + r"\s?\d[\d,.]*|\d[\d,.]*\s?" + CUR, re.I)
FREE_RE = re.compile(r"no (?:registration |conference |participation )?fee|free of charge|(?:registration|participation|attendance) is free|there is no fee|fee[- ]free", re.I)
FUND_RE = re.compile(r"\b(?:fully[- ]funded|stipends?|scholarships?|studentships?|travel (?:grants?|support|funding)|financial support|"
                     r"support (?:for (?:travel|participation|participants|students|accommodation|attendance)|is available|is provided|can be provided|will be provided)|"
                     r"accommodation (?:is |will be )?(?:covered|provided|offered)|(?:local|full) (?:support|expenses)|"
                     r"covers? (?:travel|accommodation|lodging|tuition)|subsistence|salary|tuition fees? (?:are |is )?(?:covered|waived|paid))", re.I)
FUNDED_YES = re.compile(r"fully[- ]funded|stipend|scholarship|studentship|travel (?:and |& )?(?:lodging |accommodation )?(?:grants?|funding|support)|"
                        r"lodging funding|financial support|support (?:is |can be |will be )?(?:available|provided|offered)|subsistence|allowance|"
                        r"salary|tuition fees|fellowship|support for (?:travel|participation|participants|students|accommodation)|"
                        r"accommodation (?:is |will be )?(?:covered|provided|offered)|covers? (?:travel|accommodation|lodging)|(?:local|full) (?:support|expenses)", re.I)
STUDENT_RE = re.compile(r"(?:\bstudents?|early[- ]career|young researchers?)\b[^.]{0,40}\b(?:welcome|encouraged|invited|eligible|can apply|may apply)|"
                        r"\bstudent (?:grants?|support|rates?|registration|fees?|bursar)|reduced (?:fee|rate|registration) for students|"
                        r"\bstudents? (?:CAD|USD|EUR|GBP|INR|CHF|JPY|\$|€|£|\d)|"
                        r"(?:for|aimed at|targeted at|open to|addressed to) (?:phd |doctoral |graduate |master'?s |advanced |undergraduate )?students|"
                        r"\b(?:summer|winter|spring|autumn|doctoral|phd) school\b", re.I)


def sentence_with(rx, text: str):
    for sent in re.split(r"(?<=[.!?])\s+|\s*[\n•]\s*", re.sub(r"\s+", " ", text or "")):
        if rx.search(sent):
            return short(sent.strip(" ,;:-–"), 160)
    return None


def detect_students(text: str) -> bool:
    return bool(STUDENT_RE.search(text or ""))


def is_funded(it: dict) -> bool:
    fund = it.get("funding") or ""
    if fund and not re.match(r"\s*(?:none|no |not )", fund, re.I) and not re.search(r"\bstaff\b", fund, re.I) and FUNDED_YES.search(fund):
        return True
    return bool(re.match(r"\s*(?:free|no (?:registration |participation )?fee)", it.get("fee") or "", re.I))


def detect_format(text: str):
    t = text or ""
    if re.search(r"\bhybrid\b", t, re.I):
        return "hybrid"
    if re.search(r"\b(?:fully |held )?online\b|\bvirtual (?:event|conference|meeting|workshop|school)|\bvia zoom\b|\bon zoom\b", t, re.I) and not re.search(r"\bin[- ]person\b|\bon[- ]site\b", t, re.I):
        return "online"
    if re.search(r"\bin[- ]person\b|\bon[- ]site\b", t, re.I):
        return "in person"
    return None


def detect_fee(text: str):
    t = text or ""
    if FREE_RE.search(t):
        return "Free, according to the announcement"
    for m in FEE_RE.finditer(t):
        if AMOUNT_RE.search(m.group(0)):
            return short(m.group(0).strip(" ,;:"), 140)
    return None


def detect_funding(text: str):
    return sentence_with(FUND_RE, text)


def detect_who(text: str):
    t = text or ""
    masters = None
    if re.search(r"master'?s(?: degree)? students?|M\.?Sc\.? students?|master students?|MSc students", t, re.I):
        masters = "yes"
    elif re.search(r"undergraduates? only|only (?:for )?undergraduates?", t, re.I):
        masters = "no"
    intl = None
    if re.search(r"(?:any|all) nationalit|international (?:students|applicants|candidates) (?:are )?(?:welcome|eligible|encouraged)|regardless of nationality|worldwide|open to (?:all|international)", t, re.I):
        intl = "yes"
    elif re.search(r"(?:UK|US|EU|home) (?:students|applicants|nationals) only|only (?:UK|US|EU|home) (?:students|applicants)|citizens? (?:only|or permanent residents)", t, re.I):
        intl = "limited"
    return masters, intl


# ---------------------------------------------------------------- http
def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, application/rss+xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


_ROBOTS = {}


def robots_allowed(url: str) -> bool:
    """Obey the site's robots.txt for this bot (used for the sources added later)."""
    import urllib.robotparser
    p = urllib.parse.urlsplit(url)
    host = f"{p.scheme}://{p.netloc}"
    if host not in _ROBOTS:
        rp = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(get(host + "/robots.txt").decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            rp.parse([] if e.code >= 400 and e.code not in (401, 403) else ["User-agent: *", "Disallow: /"])
        _ROBOTS[host] = rp
    return _ROBOTS[host].can_fetch(UA, url)


class Skipped(Exception):
    """A source deliberately not read on this run; earlier items are kept."""


def polite_get(url: str) -> bytes:
    if not robots_allowed(url):
        raise Skipped("the site's robots.txt does not allow this address")
    return get(url)


def get_json(url: str):
    return json.loads(get(url).decode("utf-8"))


# ---------------------------------------------------------------- url normalisation / ids
def norm_url(u: str | None) -> str:
    if not u:
        return ""
    u = u.strip()
    if u.startswith("www."):
        u = "https://" + u
    p = urllib.parse.urlsplit(u)
    host = p.netloc.lower().removeprefix("www.")
    q = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(p.query) if not k.lower().startswith("utm_")])
    path = re.sub(r"/(index\.(html?|php))?$", "", p.path)
    return f"{host}{path}" + (f"?{q}" if q else "")


def norm_title(t: str) -> str:
    t = re.sub(r"\b20\d\d\b", "", t.lower())
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def safe_https(u: str | None) -> str | None:
    if not u:
        return None
    u = u.strip()
    if u.startswith("www."):
        u = "https://" + u
    if u.startswith("http://"):
        u = "https://" + u[7:]
    return u if u.startswith("https://") else None


def clean_city(city: str) -> str:
    """'Boltzmannstr. 2, 85748 Garching' -> 'Garching' (INSPIRE sometimes stores a street address)."""
    if not re.search(r"\d", city or ""):
        return city
    last = re.sub(r"^[\d\s\-]+", "", city.split(",")[-1]).strip()
    last = re.split(r"\s+\d", last)[0].strip(" ,-")
    return last or city


# ---------------------------------------------------------------- sources
def src_inspire_conferences(today: dt.date):
    """INSPIRE-HEP conference database (JSON API)."""
    # INSPIRE's search returns nothing for grouped "or" queries, so ask once per category.
    items, seen = [], set()
    for cat in ("Gravitation and Cosmology", "Astrophysics"):
        q = f'opening_date:>{today.isoformat()} and inspire_categories.term:"{cat}"'
        items.extend(_inspire_conf_query(q, seen))
    return items


def _inspire_conf_query(q, seen):
    url = "https://inspirehep.net/api/conferences?" + urllib.parse.urlencode({"q": q, "sort": "dateasc", "size": 250})
    items, pages = [], 0
    while url and pages < 6:
        data = get_json(url)
        pages += 1
        for hit in data["hits"]["hits"]:
            md = hit.get("metadata", {})
            if md.get("control_number") in seen:
                continue
            seen.add(md.get("control_number"))
            title = (md.get("titles") or [{}])[0].get("title", "").strip()
            if not title:
                continue
            cats = [c.get("term", "") for c in md.get("inspire_categories", [])]
            desc = strip_html((md.get("short_description") or {}).get("value", ""))
            kw = " ".join(k.get("value", "") for k in md.get("keywords", []))
            text = " ".join([title, desc, kw, " ".join(a for a in md.get("acronyms", []))])
            # Judge relevance by the title and INSPIRE keywords only: descriptions of particle-physics
            # meetings often mention dark matter or cosmology in passing.
            head = " ".join([title, kw, " ".join(md.get("acronyms", []))])
            if topics_for(head):
                tps = topics_for(text)
            elif GRAVITY_RE.search(title) and not HEP_RE.search(title):
                tps = topics_for(text) or ["general"]
            else:
                continue
            addr = (md.get("addresses") or [{}])[0]
            city = clean_city(", ".join(addr.get("cities") or []))
            country = addr.get("country") or ""
            online = bool(re.search(r"online|virtual", f"{city} {title} {kw}", re.I))
            cn = md.get("control_number")
            official = safe_https(((md.get("urls") or [{}])[0]).get("value"))
            inspire_page = f"https://inspirehep.net/conferences/{cn}"
            kind = "school" if re.search(r"\bschool\b", title, re.I) else "workshop" if re.search(r"workshop|program(me)?\b", title, re.I) else "conference"
            items.append({
                "type": kind, "title": title, "host": "", "location": city or ("Online" if online else ""),
                "country": country, "region": "Online" if online and not country else region_for(country),
                "start": md.get("opening_date"), "end": md.get("closing_date"), "deadline": None,
                "deadline_note": "Check the event page for registration and abstract dates",
                "eligibility": short(desc, 200), "topics": tps,
                "format": "online" if online else detect_format(desc), "fee": detect_fee(desc),
                "funding": detect_funding(desc), "masters": detect_who(desc)[0], "international": detect_who(desc)[1],
                "students": detect_students(title + ". " + desc),
                "url": official or inspire_page, "source": inspire_page,
            })
        url = (data.get("links") or {}).get("next")
    return items


def src_inspire_jobs(today: dt.date):
    """INSPIRE-HEP jobs (PhD, master's and undergraduate positions in gr-qc / astro-ph)."""
    # One simple query per rank and category, because grouped "or" queries return nothing.
    items, seen = [], set()
    for rank in ("PHD", "MASTER", "UNDERGRADUATE"):
        for cat in ("gr-qc", "astro-ph"):
            items.extend(_inspire_jobs_query(f"status:open and ranks:{rank} and arxiv_categories:{cat}", seen))
    return items


def _inspire_jobs_query(q, seen):
    url = "https://inspirehep.net/api/jobs?" + urllib.parse.urlencode({"q": q, "sort": "mostrecent", "size": 250})
    items, pages = [], 0
    while url and pages < 2:
        data = get_json(url)
        pages += 1
        for hit in data["hits"]["hits"]:
            md = hit.get("metadata", {})
            if md.get("control_number") in seen:
                continue
            seen.add(md.get("control_number"))
            title = (md.get("position") or "").strip()
            if not title:
                continue
            ranks = md.get("ranks") or []
            if re.search(r"^master'?s (?:in|program)|degree program|\bBS, MS\b", title, re.I):
                continue  # degree programmes, not positions
            if "PHD" not in ranks and "MASTER" not in ranks and "UNDERGRADUATE" not in ranks:
                continue
            desc = strip_html(md.get("description", ""))
            cats = md.get("arxiv_categories") or []
            if topics_for(title) or (GRAVITY_RE.search(title) and (not HEP_RE.search(title) or topics_for(desc))):
                tps = topics_for(title + " " + desc) or ["general"]
            elif not HEP_RE.search(title) and len(topics_for(desc)) >= 2:
                tps = topics_for(desc)  # generic title ("PhD positions"), clearly on-topic description
            else:
                continue
            insts = ", ".join(i.get("value", "") for i in md.get("institutions", []))
            regions = md.get("regions") or []
            cn = md.get("control_number")
            page = f"https://inspirehep.net/jobs/{cn}"
            official = safe_https(((md.get("urls") or [{}])[0]).get("value"))
            kind = "phd" if "PHD" in ranks else "internship"
            items.append({
                "type": kind, "title": title, "host": insts, "location": insts,
                "country": "", "region": INSPIRE_REGION.get(regions[0], regions[0]) if regions else None,
                "start": None, "end": None, "deadline": md.get("deadline_date"),
                "deadline_note": "Application deadline listed on INSPIRE",
                "eligibility": short(desc, 220), "topics": tps,
                "format": None, "fee": detect_fee(desc), "funding": detect_funding(desc),
                "masters": "yes" if "MASTER" in ranks else ("no" if ranks == ["UNDERGRADUATE"] else detect_who(desc)[0]),
                "international": detect_who(desc)[1],
                "url": official or page, "source": page,
            })
        url = (data.get("links") or {}).get("next")
    return items


NS = {"content": "http://purl.org/rss/1.0/modules/content/"}


def _rss_field(block: str, tag: str) -> str:
    m = re.search(rf"<{tag}\b[^>]*>(.*?)</{tag}>", block, flags=re.S | re.I)
    if not m:
        return ""
    v = m.group(1).strip()
    c = re.fullmatch(r"<!\[CDATA\[(.*)\]\]>", v, flags=re.S)
    return c.group(1) if c else html.unescape(v)


def parse_rss_loose(raw: bytes):
    """Fallback for feeds with broken XML: read each <item> with simple patterns."""
    text = raw.decode("utf-8", "replace")
    for block in re.findall(r"<item\b[^>]*>(.*?)</item>", text, flags=re.S | re.I):
        cats = [re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", c.strip(), flags=re.S)
                for c in re.findall(r"<category\b[^>]*>(.*?)</category>", block, flags=re.S | re.I)]
        yield {
            "title": html.unescape(strip_html(_rss_field(block, "title"))).strip(),
            "link": _rss_field(block, "link").strip(),
            "pubDate": _rss_field(block, "pubDate"),
            "categories": cats,
            "html": _rss_field(block, "content:encoded") or _rss_field(block, "description"),
        }


def parse_rss(raw: bytes):
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        yield from parse_rss_loose(raw)
        return
    for it in root.iter("item"):
        yield {
            "title": html.unescape((it.findtext("title") or "").strip()),
            "link": (it.findtext("link") or "").strip(),
            "pubDate": it.findtext("pubDate") or "",
            "categories": [c.text or "" for c in it.findall("category")],
            "html": it.findtext("content:encoded", default="", namespaces=NS) or it.findtext("description") or "",
        }


SKIP_LINK = re.compile(r"twitter\.com|x\.com/|facebook|linkedin|hyperspace\.uni-frankfurt|lisamission\.org|wp-login|mailto:|share", re.I)
GOOD_ANCHOR = re.compile(r"website|web ?page|more info|details|apply|application|registration|register|here|homepage|indico|announcement|external", re.I)


def official_link(body_html: str) -> str | None:
    links = re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', body_html or "", flags=re.S | re.I)
    cands = [(safe_https(html.unescape(h)), strip_html(t)) for h, t in links]
    cands = [(h, t) for h, t in cands if h and not SKIP_LINK.search(h)]
    for h, t in cands:
        if GOOD_ANCHOR.search(t):
            return h
    if cands:
        return cands[0][0]
    m = re.search(r"\b(?:https?://|www\.)[^\s<>\"')]+", strip_html(body_html))
    if m:
        u = safe_https(m.group(0).rstrip(".,;"))
        if u and not SKIP_LINK.search(u):
            return u
    return None


def split_place(title: str):
    """'Event name, City, Country' -> (name, city, country)."""
    parts = [p.strip() for p in title.split(",")]
    if len(parts) >= 4 and region_for(parts[-1]) and re.fullmatch(r"[A-Z]{2}", parts[-2]):
        return ", ".join(parts[:-3]), f"{parts[-3]}, {parts[-2]}", parts[-1]
    if len(parts) >= 3 and region_for(parts[-1]):
        return ", ".join(parts[:-2]), parts[-2], parts[-1]
    if len(parts) >= 2 and region_for(parts[-1]):
        return ", ".join(parts[:-1]), "", parts[-1]
    return title, "", ""


def tidy_title(name: str, city: str):
    """Move a trailing 'in City' into the location and drop dangling date fragments."""
    name = re.sub(r"[,\s]+\d{1,2}(?:st|nd|rd|th)?\s*(?:to|-|–)?\s*$", "", name).strip(" ,–-") or name
    m = re.match(r"^(.{15,}?)\s+in\s+([A-Z][^,]*)$", name)
    if m and not city and not re.search(rf"(?<![A-Za-z]){MON}(?![a-z])", m.group(2)):
        name, city = m.group(1), m.group(2).strip()
    return name, city


def pub_date(s: str):
    try:
        return dt.datetime.strptime(s.strip()[:25].strip(), "%a, %d %b %Y %H:%M:%S").date()
    except ValueError:
        return None


POST_DEADLINE = re.compile(r"Deadline:\s*(?:</[^>]+>\s*)?(\d{4}-\d{2}-\d{2})", re.I)
POST_PAGE_LIMIT = 40
_post_pages = {"fetched": 0}


def post_page(link: str) -> str:
    """The announcement's own page on the board, for details the feed leaves out.
    Read at most POST_PAGE_LIMIT pages a run, only where robots.txt allows it."""
    if not link.startswith("https://hyperspace.uni-frankfurt.de/") or _post_pages["fetched"] >= POST_PAGE_LIMIT:
        return ""
    _post_pages["fetched"] += 1
    try:
        return polite_get(link).decode("utf-8", "replace")
    except (Skipped, OSError, ValueError):
        return ""


def deadline_from_post(page: str):
    m = POST_DEADLINE.search(page or "")
    if m:
        try:
            return dt.date.fromisoformat(m.group(1))
        except ValueError:
            pass
    body = re.search(r"<article.*?</article>", page or "", flags=re.S | re.I)
    return find_deadline(strip_html(body.group(0))) if body else None


def rss_items(feed_url: str, kind_default: str):
    out = []
    for it in parse_rss(get(feed_url)):
        text = strip_html(it["html"])
        name, city, country = split_place(it["title"])
        name, city = tidy_title(name, city)
        start, end = find_range(it["title"] + " . " + text)
        deadline = find_deadline(text)
        if not deadline or not official_link(it["html"]):
            page = post_page(it["link"])
            if page:
                deadline = deadline or deadline_from_post(page)
                if not official_link(it["html"]):
                    body = re.search(r"<article.*?</article>", page, flags=re.S | re.I)
                    if body:
                        it["html"] += body.group(0)
        if kind_default == "phd":
            kind = "phd"
        elif re.search(r"\bschool\b", name, re.I):
            kind = "school"
        elif re.search(r"workshop|program(me)?\b|focus week", name, re.I):
            kind = "workshop"
        else:
            kind = "conference"
        if kind_default != "phd" and re.search(r"postdoc|faculty|professor|lecturer|tenure|fellowships?\b", name, re.I):
            continue
        tps = topics_for(it["title"] + " " + text) or ["general"]
        out.append({
            "type": kind, "title": name, "host": "", "location": city, "country": country,
            "region": region_for(country), "start": iso(start), "end": iso(end), "deadline": iso(deadline),
            "deadline_note": "Deadline read automatically from the announcement; check the page" if deadline else "No deadline found in the announcement; check the page",
            "eligibility": short(text, 220), "topics": tps,
            "format": None if kind == "phd" else detect_format(text), "fee": detect_fee(text),
            "funding": detect_funding(text), "masters": detect_who(text)[0], "international": detect_who(text)[1],
            "students": detect_students(name + ". " + text),
            "url": official_link(it["html"]) or it["link"], "source": it["link"],
            "_posted": iso(pub_date(it["pubDate"])), "_raw_title": it["title"],
        })
    return out


def src_hyperspace_conferences(today):
    return rss_items("https://hyperspace.uni-frankfurt.de/category/conferences/feed/", "event")


def src_hyperspace_phd(today):
    return rss_items("https://hyperspace.uni-frankfurt.de/tag/phd/feed/", "phd")


LISA_DATE = re.compile(
    rf"(?:\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|-|–)\s*\d{{1,2}}(?:st|nd|rd|th)?\s+{MON}(?![a-z])"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+{MON}(?![a-z])|(?<![A-Za-z]){MON}(?![a-z])\s*\d)", re.I)


def lisa_title(raw: str):
    """'Name, June 21-26th 2027 in Görlitz, Germany' -> ('Name', 'Görlitz', 'Germany')."""
    m = LISA_DATE.search(raw)
    if not m:
        name, city, country = split_place(raw)
        name, city = tidy_title(name, city)
        return name, city, country
    name = raw[:m.start()].strip(" ,–-:") or raw
    tail = raw[m.start():]
    loc = re.search(r"\b(?:in|at)\s+(.+)$", tail)
    place = loc.group(1) if loc else tail.rsplit(",", 1)[-1] if "," in tail else ""
    place = place.strip(" ,.")
    if re.search(r"\d", place):
        place = ""
    bits = [b.strip() for b in place.split(",") if b.strip()]
    country = ""
    if len(bits) > 1 and region_for(bits[-1]):
        country = bits.pop()
    return name, ", ".join(bits), country


def src_lisa_conferences(today):
    items = rss_items("https://www.lisamission.org/category/news/conferences/feed/", "event")
    for it in items:
        name, city, country = lisa_title(it.pop("_raw_title"))
        it["title"], it["location"] = name, city
        if country:
            it["country"], it["region"] = country, region_for(country)
    return items


# jobs.ac.uk publishes RSS feeds per subject area for syndication; the first address that works is used.
# Not in SOURCES yet: none of these addresses answered on the first test run (HTTP 404).
JOBSAC_FEEDS = ["https://www.jobs.ac.uk/feeds/subject-areas/physics-and-astronomy",
                "https://www.jobs.ac.uk/feeds/subject-areas/physical-and-environmental-sciences/physics-and-astronomy",
                "https://www.jobs.ac.uk/feeds/subject-areas/physical-and-environmental-sciences",
                "https://www.jobs.ac.uk/feeds/subject-areas/physics"]
POSITION_RE = re.compile(r"\bph\.?d\b|studentship|doctoral|scholarship|\bDTP\b|\bCDT\b|internship|summer (?:student|placement|research)", re.I)


def src_jobsac(today):
    raw, last = None, None
    for url in JOBSAC_FEEDS:
        try:
            raw = polite_get(url)
            if b"<item" in raw:
                break
        except Skipped:
            raise
        except Exception as e:  # try the next address
            last, raw = e, None
    if raw is None:
        raise last or RuntimeError("no feed address worked")
    out = []
    for it in parse_rss(raw):
        title = strip_html(it["title"]).strip()
        text = strip_html(it["html"])
        if not POSITION_RE.search(title) or re.search(r"postdoc|lecturer|professor|fellow\b|research (?:associate|assistant)", title, re.I):
            continue
        if topics_for(title) or (GRAVITY_RE.search(title) and (not HEP_RE.search(title) or topics_for(text))):
            tps = topics_for(title + " " + text) or ["general"]
        else:
            continue
        kind = "internship" if re.search(r"intern|summer", title, re.I) else "phd"
        host = ""
        m = re.search(r"\b((?:University|Imperial|King's|Queen Mary|UCL|Durham|Cardiff|Swansea)[^,;|\n]{0,60})", text)
        if m:
            host = m.group(1).strip()
        dl = find_deadline(text) or (find_dates(re.search(r"clos\w*[^.]{0,60}", text, re.I).group(0))[0][1]
                                       if re.search(r"clos\w*[^.]{0,60}", text, re.I) and find_dates(re.search(r"clos\w*[^.]{0,60}", text, re.I).group(0)) else None)
        link = safe_https(it["link"])
        if not link:
            continue
        out.append({
            "type": kind, "title": title, "host": host, "location": host, "country": "UK", "region": "Europe",
            "start": None, "end": None, "deadline": iso(dl),
            "deadline_note": "Closing date read from the jobs.ac.uk listing; check the page" if dl else "No closing date found in the feed; check the page",
            "eligibility": short(text, 220), "topics": tps, "format": None,
            "fee": None, "funding": detect_funding(text), "masters": detect_who(text)[0], "international": detect_who(text)[1],
            "students": True, "url": link, "source": link, "_posted": iso(pub_date(it["pubDate"])),
        })
    return out


ICTP_ICS = "https://indico.ictp.it/category/2l131/events.ics"


def utc_hour() -> int:
    return dt.datetime.now(dt.timezone.utc).hour


def parse_ics(raw: bytes):
    text = raw.decode("utf-8", "replace").replace("\r\n", "\n")
    text = re.sub(r"\n[ \t]", "", text)  # unfold long lines
    for block in re.findall(r"BEGIN:VEVENT\n(.*?)\nEND:VEVENT", text, flags=re.S):
        ev = {}
        for line in block.split("\n"):
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k = k.split(";", 1)[0].upper()
            v = v.replace("\\n", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")
            ev.setdefault(k, v.strip())
        yield ev


def ics_dt(v: str):
    m = re.match(r"(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2}))?", v or "")
    if not m:
        return None
    return dt.datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4] or 0), int(m[5] or 0))


def ics_date(v: str):
    m = re.match(r"(\d{4})(\d{2})(\d{2})", v or "")
    return dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None


EVENT_WORD = re.compile(r"conference|workshop|school|symposium|program(?:me)?\b|congress|forum|summit|lectures|"
                        r"\bdays\b|meeting on|annual meeting|colloquium on|focus week|retreat", re.I)
INTERNAL_WORD = re.compile(r"seminar|journal club|group meeting|telecon|\bcall\b|committee|review|weekly|bi-?weekly|internal|"
                           r"collaboration|plenary|general assembly|board|council|kick-?off|steering|working group|\bWG\b|"
                           r"task force|commissioning|run planning|test event|sandbox|visit\b|retreat|group (?:day|meeting)|\bweek\b(?! ?school)", re.I)

# Public Indico servers of institutes active in these topics. Each one's category calendar export (.ics)
# lists the public upcoming events of that category and its subcategories; no login or key is used.
INDICO = [
    # name, calendar export, default city, default country, (start, end) UTC hours the site asks robots to keep to
    ("ICTP Trieste (Indico)", "https://indico.ictp.it/category/2l131/events.ics", "Trieste", "Italy", (20, 8)),
    ("EGO / Virgo / Einstein Telescope (Indico)", "https://indico.ego-gw.it/category/0/events.ics", "", "", None),
    ("Perimeter Institute (Indico)", "https://events.perimeterinstitute.ca/category/0/events.ics", "Waterloo", "Canada", None),
    ("Nikhef (Indico)", "https://indico.nikhef.nl/category/0/events.ics", "Amsterdam", "Netherlands", None),
    ("Nordita (Indico)", "https://indico.fysik.su.se/category/0/events.ics", "Stockholm", "Sweden", None),
    ("GSSI L'Aquila (Indico)", "https://indico.gssi.it/category/0/events.ics", "L'Aquila", "Italy", None),
    ("Niels Bohr Institute (Indico)", "https://indico.nbi.ku.dk/category/0/events.ics", "Copenhagen", "Denmark", None),
    ("Kavli IPMU (Indico)", "https://indico.ipmu.jp/category/0/events.ics", "Kashiwa", "Japan", None),
    ("IN2P3 France (Indico)", "https://indico.in2p3.fr/category/0/events.ics", "", "France", None),
    ("CNRS mathematics (Indico)", "https://indico.math.cnrs.fr/category/0/events.ics", "", "France", None),
]


def utc_in(hours) -> bool:
    if not hours:
        return True
    a, b = hours
    h = utc_hour()
    return a <= h < b if a < b else (h >= a or h < b)


def indico_source(ics_url, city, country, hours):
    def src(today):
        if not utc_in(hours):
            raise Skipped(f"read only during the hours the site asks robots to visit ({hours[0]:02d}:00 to {hours[1]:02d}:00 UTC)")
        out = []
        raw = polite_get(ics_url)
        evs = list(parse_ics(raw))
        src.stats = {"events_in_calendar": len(evs),
                     "upcoming": sum(1 for e in evs if (ics_date(e.get("DTSTART")) or dt.date.min) >= today),
                     "looks_like_calendar": raw.lstrip()[:15].upper().startswith(b"BEGIN:VCALENDAR")}
        why = src.stats.setdefault("dropped", {})
        drop = lambda k: why.__setitem__(k, why.get(k, 0) + 1)
        host = urllib.parse.urlsplit(ics_url).netloc
        for ev in evs:
            title = re.sub(r"\s*\((?:smr|SMR) \d+\)\s*$", "", ev.get("SUMMARY", "")).strip()
            sdt, edt = ics_dt(ev.get("DTSTART")), ics_dt(ev.get("DTEND"))
            start, end = (sdt.date() if sdt else None), (edt.date() if edt else None)
            if not title or not start or start < today or start > today + dt.timedelta(days=550):
                drop("past or undated"); continue
            long_event = bool(sdt and edt and (edt - sdt) >= dt.timedelta(hours=20))
            if INTERNAL_WORD.search(title) or not (EVENT_WORD.search(title) or long_event):
                drop("seminar or internal meeting"); continue
            desc = strip_html(ev.get("DESCRIPTION", ""))
            if not (topics_for(title) or (GRAVITY_RE.search(title) and not HEP_RE.search(title))):
                drop("off topic"); continue
            link = safe_https(ev.get("URL"))
            if not link:
                m = re.match(r"indico-event-(\d+)@", ev.get("UID", ""))
                link = f"https://{host}/event/{m[1]}/" if m else None
            if not link:
                drop("no link"); continue
            kind = "school" if re.search(r"\bschool\b|college", title, re.I) else "workshop" if re.search(r"workshop|program|focus week|retreat", title, re.I) else "conference"
            place = ev.get("LOCATION", "").strip()
            name, pcity, pcountry = split_place(place) if place else ("", "", "")
            loc = pcity or (place if place and len(place) <= 40 and not re.search(r"\d|room|hall|auditorium|building|zoom", place, re.I) else city)
            ctry = pcountry or country
            dl = find_deadline(desc)
            online = bool(re.search(r"\bonline\b|virtual|zoom", place + " " + title, re.I)) and not re.search(r"hybrid", desc, re.I)
            out.append({
                "type": kind, "title": title, "host": "", "location": loc or ("Online" if online else ""), "country": ctry,
                "region": "Online" if online and not ctry else region_for(ctry),
                "start": iso(start), "end": iso(end), "deadline": iso(dl),
                "deadline_note": "Deadline read from the event page text; check the page" if dl else "Check the event page for registration and application dates",
                "eligibility": short(desc, 220), "topics": topics_for(title + " " + desc) or ["general"],
                "format": "online" if online else detect_format(desc), "fee": detect_fee(desc), "funding": detect_funding(desc),
                "masters": detect_who(desc)[0], "international": detect_who(desc)[1],
                "students": detect_students(title + ". " + desc) or kind == "school", "url": link, "source": link,
            })
        return out
    return src


def src_ictp(today):
    return indico_source(*INDICO[0][1:])(today)


SOURCES = [
    ("INSPIRE conferences", "https://inspirehep.net/conferences", src_inspire_conferences),
    ("INSPIRE jobs (PhD, master's, undergraduate)", "https://inspirehep.net/jobs", src_inspire_jobs),
    ("Hyperspace conferences (GR community board)", "https://hyperspace.uni-frankfurt.de/category/conferences/", src_hyperspace_conferences),
    ("Hyperspace PhD positions", "https://hyperspace.uni-frankfurt.de/tag/phd/", src_hyperspace_phd),
    ("LISA Consortium conference news", "https://www.lisamission.org/category/news/conferences/", src_lisa_conferences),
] + [(name, ics.rsplit("/", 1)[0] + "/", indico_source(ics, city, ctry, hours)) for name, ics, city, ctry, hours in INDICO]


# ---------------------------------------------------------------- merge
def is_expired(it: dict, today: dt.date) -> bool:
    def d(k):
        v = it.get(k)
        try:
            return dt.date.fromisoformat(v) if v else None
        except ValueError:
            return None
    dl, st, en = d("deadline"), d("start"), d("end")
    if dl and dl < today:
        return True
    if st and st < today and it.get("type") != "phd":
        return True
    if en and en < today:
        return True
    if not (dl or st or en):
        seen = d("first_seen") or d("_posted")
        if seen and (today - seen).days > NO_DEADLINE_KEEP_DAYS:
            return True
    return False


EVENT_TYPES = {"conference", "workshop", "school"}
GENERIC_POSITION = set("phd ph d position studentship opportunity opportunitie funded fully program programme call application "
                       "master msc m sc internship intern student summer research year".split())
STOP = set("the a an of on in at for and to from with by its new 1st 2nd 3rd th st nd rd".split())


def sig_words(title: str) -> list:
    t = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\b(?:19|20)\d\d\b", " ", t)
    t = re.sub(r"\b(gw|grb|frb)\s+(\d{6})", r"\1\2", t)
    out = []
    for w in re.findall(r"[a-z0-9]+", t):
        if w in STOP:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def dates_close(a, b, days=7) -> bool:
    if not a or not b:
        return True
    try:
        return abs((dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days) <= days
    except ValueError:
        return True


def same_event(a: dict, b: dict) -> bool:
    """Loose match for the same event listed under slightly different titles."""
    if a.get("type") in EVENT_TYPES and b.get("type") in EVENT_TYPES:
        if not dates_close(a.get("start"), b.get("start")):
            return False
    elif a.get("type") == b.get("type"):
        # positions: only when both give the same deadline
        if not a.get("deadline") or a.get("deadline") != b.get("deadline"):
            return False
    else:
        return False
    wa, wb = sig_words(a.get("title", "")), sig_words(b.get("title", ""))
    sa, sb = set(wa), set(wb)
    if a.get("type") not in EVENT_TYPES:
        sa, sb = sa - GENERIC_POSITION, sb - GENERIC_POSITION
        same_place = (a.get("location") or "").strip().lower() == (b.get("location") or "").strip().lower() != ""
        if min(len(sa), len(sb)) < (2 if same_place else 3):
            return False
        return (len(sa & sb) / min(len(sa), len(sb)) >= 0.75
                and (same_place or len(sa & sb) / len(sa | sb) >= 0.5))
    if a.get("start") and b.get("start") and any(re.fullmatch(r"[a-z]+\d{4,}[a-z]?", w) for w in sa & sb):
        return True  # same dates and the same code name, e.g. GW170817
    if min(len(sa), len(sb)) < 3:
        return False
    if len(sa & sb) / min(len(sa), len(sb)) >= 0.75 or len(sa & sb) / len(sa | sb) >= 0.6:
        return True
    return len(wa) >= 4 and len(wb) >= 4 and wa[:4] == wb[:4]


def merge(manual: list, scraped: list, previous: dict, today: dt.date):
    by_url, by_title, out = {}, {}, []

    def add(it, origin):
        key_u = norm_url(it.get("url"))
        key_t = norm_title(it.get("title", "")) + "|" + (it.get("start") or "")
        if (key_u and key_u in by_url) or key_t in by_title:
            return False
        if any(same_event(it, o) for o in out):
            return False
        for k in ("url", "source"):
            it[k] = safe_https(it.get(k)) if it.get(k) else None
        if not it.get("url"):
            return False
        it["origin"] = origin
        it["id"] = key_u or key_t
        if it.get("students") is None:
            it["students"] = detect_students(" ".join(str(it.get(k) or "") for k in ("title", "eligibility", "who_note", "fee", "funding")))
        it["funded"] = is_funded(it)
        extra = [t for t in ("nr", "pta", "mma", "ns")
                 if TOPIC_RE[t].search(" ".join(str(it.get(k) or "") for k in ("title", "eligibility", "who_note")))]
        it["topics"] = [t for t in (it.get("topics") or []) if t != "general" or not extra] + [t for t in extra if t not in (it.get("topics") or [])]
        prev = previous.get(it["id"])
        it["first_seen"] = (prev or {}).get("first_seen") or it.get("_posted") or today.isoformat()
        it.pop("_posted", None)
        it.pop("_raw_title", None)
        if is_expired(it, today):
            return False
        if key_u:
            by_url[key_u] = it
        by_title[key_t] = it
        out.append(it)
        return True

    for it in manual:
        add(dict(it), "manual")
    for it in scraped:
        add(dict(it), "auto")
    return out


TYPE_LABEL = {"conference": "Conference", "workshop": "Workshop", "school": "School",
              "phd": "PhD position", "internship": "Internship"}


def site_url() -> str:
    """Address of the GitHub Pages site, worked out from the repository the workflow runs in."""
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in repo:
        owner, name = repo.split("/", 1)
        if name.lower() == f"{owner.lower()}.github.io":
            return f"https://{owner.lower()}.github.io/"
        return f"https://{owner.lower()}.github.io/{urllib.parse.quote(name)}/"
    return os.environ.get("SITE_URL", "https://example.invalid/")


def build_feed(items: list, now: dt.datetime, limit: int = 60) -> str:
    """RSS 2.0 feed of the newest listings. Every value is XML-escaped."""
    site = site_url()
    newest = sorted(items, key=lambda it: (it.get("first_seen") or "", it.get("title", "")), reverse=True)[:limit]
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
           "<channel>",
           "<title>Gravity &amp; cosmology opportunities</title>",
           f"<link>{escape(site)}</link>",
           f'<atom:link href="{escape(site + "feed.xml", {chr(34): "&quot;"})}" rel="self" type="application/rss+xml"/>',
           "<description>New conferences, workshops, schools, PhD positions and internships in gravitational waves, "
           "tests of GR, cosmology, black holes and related topics. Updated daily.</description>",
           "<language>en</language>",
           f"<lastBuildDate>{format_datetime(now)}</lastBuildDate>"]
    for it in newest:
        url = safe_https(it.get("url"))
        if not url:
            continue
        place = ", ".join(x for x in (it.get("location"), it.get("country")) if x) or "Location not stated"
        when = " to ".join(x for x in (it.get("start"), it.get("end")) if x) or "Dates not stated"
        bits = [TYPE_LABEL.get(it.get("type"), "Listing"), place, when,
                "Deadline: " + (it.get("deadline") or "not stated")]
        if it.get("format"):
            bits.append("Format: " + it["format"])
        if it.get("fee"):
            bits.append("Fee: " + it["fee"])
        try:
            seen = dt.datetime.combine(dt.date.fromisoformat(it.get("first_seen") or ""), dt.time(0, 0), dt.timezone.utc)
        except ValueError:
            seen = now
        out += ["<item>",
                f"<title>{escape(TYPE_LABEL.get(it.get('type'), 'Listing') + ': ' + it.get('title', ''))}</title>",
                f"<link>{escape(url)}</link>",
                f'<guid isPermaLink="false">{escape(it.get("id") or url)}</guid>',
                f"<pubDate>{format_datetime(seen)}</pubDate>",
                f"<description>{escape(' · '.join(bits))}</description>",
                "</item>"]
    out += ["</channel>", "</rss>", ""]
    return "\n".join(out)


def main(argv=None):
    today = dt.date.today()
    manual = json.loads(MANUAL.read_text("utf-8"))["items"]
    prev_doc = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {"items": [], "sources": []}
    previous = {it["id"]: it for it in prev_doc.get("items", []) if it.get("id")}

    scraped, status = [], []
    for name, home, fn in SOURCES:
        try:
            got = fn(today)
            for g in got:
                g["source_name"] = name
            scraped.extend(got)
            status.append({"name": name, "url": home, "ok": True, "found": len(got), **getattr(fn, "stats", {})})
            print(f"[ok]   {name}: {len(got)} items")
        except Skipped as e:  # deliberately not read today: keep what we had
            kept = [dict(it) for it in prev_doc.get("items", []) if it.get("source_name") == name]
            scraped.extend(kept)
            status.append({"name": name, "url": home, "ok": None, "found": len(kept), "note": f"not read on this run: {e}; kept {len(kept)} from before"})
            print(f"[skip] {name}: {e}")
        except Exception as e:  # keep yesterday's items from a source that failed today
            kept = [dict(it) for it in prev_doc.get("items", []) if it.get("source_name") == name]
            scraped.extend(kept)
            status.append({"name": name, "url": home, "ok": False, "found": 0, "kept_from_before": len(kept), "error": f"{type(e).__name__}: {e}"[:200]})
            print(f"[FAIL] {name}: {e} (kept {len(kept)} from the last run)", file=sys.stderr)

    items = merge(manual, scraped, previous, today)
    items.sort(key=lambda it: (it.get("deadline") or "9999", it.get("start") or "9999", it["title"].lower()))
    doc = {
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(items),
        "sources": status,
        "items": items,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", "utf-8")
    FEED.write_text(build_feed(items, dt.datetime.now(dt.timezone.utc)), "utf-8")
    counts = {}
    for it in items:
        counts[it["type"]] = counts.get(it["type"], 0) + 1
    print(f"wrote {len(items)} items: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
