#!/usr/bin/env python3
"""Weekly data refresh for nauseatinghypocrisy.com.

Pulls only free, official or open public sources and writes data/members.json
and data/meta.json. Parsed disclosure filings are cached in data/cache so each
weekly run only downloads filings it has not seen before.

Sources
  roster        unitedstates/congress-legislators (public domain)
  votes         Voteview roll-call files (built from House Clerk / Senate records)
  bills         govinfo.gov BILLSTATUS bulk data (GPO / Library of Congress)
  disclosures   House Clerk financial disclosure index and filings
"""
import concurrent.futures
import csv
import datetime as dt
import io
import json
import math
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
UA = "nauseatinghypocrisy.com data refresh (public records; weekly)"
TODAY = dt.date.today()

ROSTER_URL = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
VOTEVIEW = "https://voteview.com/static/data/out/{kind}/HS{c}_{kind}.csv"
BILLZIP = "https://www.govinfo.gov/bulkdata/BILLSTATUS/{c}/{t}/BILLSTATUS-{c}-{t}.zip"
FD_ZIP = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{y}FD.zip"
PTR_PDF = "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{y}/{d}.pdf"
FD_PDF = "https://disclosures-clerk.house.gov/public_disc/financial-pdfs/{y}/{d}.pdf"
PHOTO = "https://unitedstates.github.io/images/congress/225x275/{b}.jpg"
BILL_TYPES = ["hr", "s", "hjres", "sjres", "hres", "sres", "hconres", "sconres"]
BILL_SLUG = {
    "hr": "house-bill", "s": "senate-bill", "hjres": "house-joint-resolution",
    "sjres": "senate-joint-resolution", "hres": "house-resolution",
    "sres": "senate-resolution", "hconres": "house-concurrent-resolution",
    "sconres": "senate-concurrent-resolution",
}
BILL_LABEL = {
    "hr": "H.R.", "s": "S.", "hjres": "H.J.Res.", "sjres": "S.J.Res.",
    "hres": "H.Res.", "sres": "S.Res.", "hconres": "H.Con.Res.", "sconres": "S.Con.Res.",
}
PASSAGE_RE = re.compile(
    r"^(On Passage|On Motion to Suspend the Rules and (Pass|Agree)|On the Joint Resolution"
    r"|On Agreeing to the Resolution|On the Resolution|On the Concurrent Resolution)", re.I)
STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
    "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
    "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "DC": "District of Columbia", "PR": "Puerto Rico", "GU": "Guam", "VI": "U.S. Virgin Islands",
    "AS": "American Samoa", "MP": "Northern Mariana Islands",
}
NONVOTING = {"DC", "PR", "GU", "VI", "AS", "MP"}
warnings = []


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def warn(msg):
    warnings.append(msg)
    log("WARN", msg)


def http(url, tries=4):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            last = e
        except Exception as e:  # network hiccup: retry
            last = e
        time.sleep(2 * (i + 1))
    raise RuntimeError(f"failed to fetch {url}: {last}")


def congress_for(day):
    y = day.year
    if (day.month, day.day) < (1, 3):
        y -= 1
    return (y - 1789) // 2 + 1


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", s.lower())


def pdate(s):
    return dt.date.fromisoformat(s[:10])


# ---------------------------------------------------------------- roster
def load_roster():
    raw = json.loads(http(ROSTER_URL))
    members, slugs = [], {}
    for p in raw:
        terms = p["terms"]
        cur = terms[-1]
        if pdate(cur["end"]) < TODAY:
            continue
        chamber = "senate" if cur["type"] == "sen" else "house"
        party = {"Democrat": "D", "Republican": "R"}.get(cur["party"], "I")
        caucus = {"Democrat": "D", "Republican": "R"}.get(cur.get("caucus", cur["party"]), party)
        days = sum((min(pdate(t["end"]), TODAY) - pdate(t["start"])).days
                   for t in terms if pdate(t["start"]) <= TODAY)

        def full_terms(kind, min_days):
            # terms already completed, counted the way H.J.Res.12 counts them
            return sum(1 for t in terms[:-1] if t["type"] == kind
                       and (pdate(t["end"]) - pdate(t["start"])).days > min_days)

        name = p["name"].get("official_full") or f'{p["name"]["first"]} {p["name"]["last"]}'
        slug = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name)
                      .encode("ascii", "ignore").decode().lower()).strip("-")
        if slug in slugs:
            slug = f'{slug}-{cur["state"].lower()}'
        slugs[slug] = 1
        st = cur["state"]
        if chamber == "senate":
            title, seat = "Senator", STATES.get(st, st)
        else:
            d = cur.get("district", 0)
            title = "Delegate" if st in NONVOTING else "Representative"
            if st == "PR":
                title = "Resident Commissioner"
            seat = f"{STATES.get(st, st)} " + ("at large" if d in (0, None) else f"district {d}")
        members.append({
            "id": p["id"]["bioguide"], "slug": slug, "name": name,
            "last": p["name"]["last"], "first": p["name"]["first"],
            "party": party, "team": caucus, "chamber": chamber, "title": title,
            "state": st, "district": cur.get("district"), "seat": seat,
            "voting": st not in NONVOTING,
            "since": terms[0]["start"], "years": round(days / 365.25, 1),
            "term_ends": cur["end"],
            "house_terms_done": full_terms("rep", 365),
            "senate_terms_done": full_terms("sen", 3 * 365),
            "website": cur.get("url"), "photo": PHOTO.format(b=p["id"]["bioguide"]),
            "votes": None, "trades": None, "net_worth": None, "findings": [],
        })
    return members


# ---------------------------------------------------------------- votes
def vote_url(congress, chamber, session, num, date):
    if chamber == "House":
        return f"https://clerk.house.gov/Votes/{date[:4]}{int(num)}"
    return (f"https://www.senate.gov/legislative/LIS/roll_call_votes/vote{congress}{session}/"
            f"vote_{congress}_{session}_{int(num):05d}.htm")


def load_votes(congress, by_id):
    out = {"latest": None, "rollcalls": 0, "nays": {}, "passage": {}}
    files = {}
    for kind in ("members", "rollcalls", "votes"):
        b = http(VOTEVIEW.format(kind=kind, c=congress))
        if not b:
            warn(f"Voteview has no {kind} file for the {congress}th Congress yet")
            return out
        files[kind] = list(csv.DictReader(io.StringIO(b.decode("utf-8", "replace"))))
    icpsr = {(r["chamber"], r["icpsr"]): r["bioguide_id"] for r in files["members"] if r["bioguide_id"]}
    rcs = {}
    for r in files["rollcalls"]:
        rcs[(r["chamber"], r["rollnumber"])] = r
        if not out["latest"] or r["date"] > out["latest"]:
            out["latest"] = r["date"]
    out["rollcalls"] = len(rcs)
    tally = {}
    for v in files["votes"]:
        bio = icpsr.get((v["chamber"], v["icpsr"]))
        if bio not in by_id:
            continue
        code = int(float(v["cast_code"] or 0))
        if code == 0:
            continue
        t = tally.setdefault(bio, [0, 0])
        t[0] += 1
        if code == 9:
            t[1] += 1
        if code <= 6:
            rc = rcs.get((v["chamber"], v["rollnumber"]))
            if rc and rc["bill_number"] and PASSAGE_RE.match(rc["vote_question"] or ""):
                key = (v["chamber"], v["rollnumber"])
                out["passage"].setdefault(key, {})[bio] = code <= 3
                if code >= 4:
                    out["nays"].setdefault(bio, []).append(rc)
    for bio, (n, missed) in tally.items():
        by_id[bio]["votes"] = {
            "eligible": n, "cast": n - missed, "missed": missed,
            "missed_pct": round(100 * missed / n, 1) if n else None,
        }
    return out


# ---------------------------------------------------------------- bills
def load_bills(congress, wanted):
    """Return sponsor data for the bills in `wanted` (set of ids like 'hr396')."""
    bills = {}
    types = sorted({re.match(r"[a-z]+", w).group() for w in wanted})
    for t in types:
        b = http(BILLZIP.format(c=congress, t=t))
        if not b:
            warn(f"no BILLSTATUS archive for {t} in the {congress}th Congress")
            continue
        z = zipfile.ZipFile(io.BytesIO(b))
        for w in wanted:
            if re.match(r"[a-z]+", w).group() != t:
                continue
            name = f"BILLSTATUS-{congress}{w}.xml"
            try:
                bill = ET.fromstring(z.read(name)).find("bill")
            except KeyError:
                warn(f"bill {w} not found in govinfo bulk data")
                continue
            num = bill.findtext("number")
            backers = {}
            for s in bill.findall("sponsors/item"):
                backers[s.findtext("bioguideId")] = {"role": "sponsor", "date": bill.findtext("introducedDate")}
            for c in bill.findall("cosponsors/item"):
                if c.findtext("sponsorshipWithdrawnDate"):
                    continue
                backers.setdefault(c.findtext("bioguideId"),
                                   {"role": "cosponsor", "date": c.findtext("sponsorshipDate")})
            titles = " | ".join(i.findtext("title") or "" for i in bill.findall("titles/item"))
            bills[w] = {
                "id": w, "label": f"{BILL_LABEL[t]} {num}", "title": bill.findtext("title") or "",
                "all_titles": titles, "backers": backers,
                "url": f"https://www.congress.gov/bill/{congress}th-congress/{BILL_SLUG[t]}/{num}",
            }
    return bills


# ---------------------------------------------------------------- House disclosures
TX_RE = re.compile(
    r"(?:^|\s)(P|S \(partial\)|S|E)\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s+"
    r"(\$[\d,]+(?:\s*-\s*\$[\d,]+)?|Over\s+\$[\d,]+)")
TAG_RE = re.compile(r"\[([A-Z]{2})\]")
RANGE_RE = re.compile(r"\$([\d,]+)\s*-\s*\$([\d,]+)|(?:Spouse/DC\s+)?Over\s+\$([\d,]+)")
ASSET_BANDS = {(1, 1000), (1001, 15000), (15001, 50000), (50001, 100000), (100001, 250000),
               (250001, 500000), (500001, 1000000), (1000001, 5000000), (5000001, 25000000),
               (25000001, 50000000)}
INCOME_WORD = re.compile(
    r"(dividends?|interest|rent|gains?|royalt\w+|deferred|income|distributions?)\W*$", re.I)
SECTION_RE = re.compile(r"^S\s+([A-J])\s*:", re.M)
OWN_BILL_MIN_YEA_SHARE = 2 / 3


def pdf_text(data):
    import pypdf
    reader = pypdf.PdfReader(io.BytesIO(data))
    # the House forms set small caps as NUL-padded glyphs; treat them as spaces
    return "\n".join((pg.extract_text() or "") for pg in reader.pages).replace("\x00", " ")


def mdy(s):
    m, d, y = s.split("/")
    return f"{y}-{m}-{d}"


def parse_ptr(text):
    txs, prev = [], 0
    for m in TX_RE.finditer(text):
        tags = TAG_RE.findall(text[prev:m.start()])
        if not tags:
            after = TAG_RE.search(text[m.end():m.end() + 80])
            tags = [after.group(1)] if after else ["??"]
        try:
            date, notif = mdy(m.group(2)), mdy(m.group(3))
            dt.date.fromisoformat(date)
        except ValueError:
            continue
        txs.append({"t": m.group(1)[0], "d": date, "n": notif, "k": tags[-1],
                    "a": re.sub(r"\s+", " ", m.group(4))})
        prev = m.end()
    return txs


def band(m):
    if m.group(3):
        v = int(m.group(3).replace(",", "")) + 1
        return v, v
    return int(m.group(1).replace(",", "")), int(m.group(2).replace(",", ""))


def parse_annual(text):
    """Sum the disclosed value bands on Schedule A (assets) and Schedule D (liabilities)."""
    marks = [(m.group(1), m.start()) for m in SECTION_RE.finditer(text)]
    sect = {}
    for i, (letter, pos) in enumerate(marks):
        end = marks[i + 1][1] if i + 1 < len(marks) else len(text)
        sect.setdefault(letter, "")
        sect[letter] += text[pos:end]
    if "A" not in sect:
        return None
    a_min = a_max = l_min = l_max = n_a = n_l = 0
    open_ended = False  # an "Over $50,000,000" band has no disclosed ceiling
    # Bands often wrap across lines ("$250,001 -\n$500,000"), so scan the whole
    # section. On Schedule A each asset row holds a value band and sometimes an
    # income band; the income band always follows an income type or the value band.
    text_a, prev_end = sect["A"], -1
    for m in RANGE_RE.finditer(text_a):
        before = text_a[max(0, m.start() - 40):m.start()]
        follows_band = prev_end >= 0 and not text_a[prev_end:m.start()].strip()
        prev_end = m.end()
        if follows_band or INCOME_WORD.search(before.rstrip()):
            continue
        lo, hi = band(m)
        if lo != hi and (lo, hi) not in ASSET_BANDS:
            continue
        a_min += lo; a_max += hi; n_a += 1
        open_ended = open_ended or lo == hi
    for m in RANGE_RE.finditer(sect.get("D", "")):
        lo, hi = band(m)
        l_min += lo; l_max += hi; n_l += 1
    return {"assets_min": a_min, "assets_max": a_max, "liab_min": l_min, "liab_max": l_max,
            "n_assets": n_a, "n_liab": n_l, "open": open_ended}


def load_cache(name):
    p = CACHE / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_cache(name, obj):
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / name).write_text(json.dumps(obj, separators=(",", ":"), sort_keys=True), encoding="utf-8")


def fd_index(year):
    b = http(FD_ZIP.format(y=year))
    if not b:
        return []
    z = zipfile.ZipFile(io.BytesIO(b))
    root = ET.fromstring(z.read(f"{year}FD.xml"))
    rows = []
    for m in root:
        r = {e.tag: (e.text or "").strip() for e in m}
        try:
            mo, d, y = r["FilingDate"].split("/")
            r["filed"] = f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
        except ValueError:
            continue
        rows.append(r)
    return rows


def match_house(row, seats):
    sd = row.get("StateDst", "")
    if len(sd) < 4 or not sd[2:].isdigit():
        return None
    m = seats.get((sd[:2], int(sd[2:])))
    if not m:
        return None
    a, b = norm(row.get("Last")), norm(m["last"])
    return m if a and b and (a in b or b in a) else None


def fetch_parsed(jobs, cache, parser, label):
    """jobs: list of (docid, url). Downloads and parses anything not cached."""
    todo = [(d, u) for d, u in jobs if d not in cache]
    log(f"{label}: {len(jobs)} filings, {len(todo)} new to download")

    def work(job):
        docid, url = job
        try:
            data = http(url)
            if not data:
                return docid, {"err": "missing"}
            text = pdf_text(data)
            if len(text.strip()) < 200:
                return docid, {"err": "scanned"}  # paper filing, no text layer
            return docid, {"r": parser(text)}
        except Exception as e:  # a bad PDF must not sink the whole run
            return docid, {"err": f"parse: {type(e).__name__}"}

    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        for i, (docid, res) in enumerate(ex.map(work, todo), 1):
            cache[docid] = res
            if i % 100 == 0:
                log(f"  {label}: {i}/{len(todo)}")


def load_house_disclosures(members, first_year):
    seats = {(m["state"], m["district"] or 0): m for m in members if m["chamber"] == "house"}
    ptr_cache, fd_cache = load_cache("house_ptr.json"), load_cache("house_annual.json")
    stats = {"ptr_filings": 0, "ptr_unreadable": 0, "annual_filings": 0, "annual_unreadable": 0}

    # --- periodic transaction reports
    ptrs = []
    for year in range(first_year, TODAY.year + 1):
        for row in fd_index(year):
            if row.get("FilingType") != "P":
                continue
            m = match_house(row, seats)
            if m:
                ptrs.append((m, row, year))
    fetch_parsed([(r["DocID"], PTR_PDF.format(y=y, d=r["DocID"])) for _, r, y in ptrs],
                 ptr_cache, parse_ptr, "House PTRs")
    save_cache("house_ptr.json", ptr_cache)
    for m in members:
        if m["chamber"] == "house":
            m["trades"] = {"by_year": {}, "purchases": [], "unreadable": 0}
    for m, row, year in ptrs:
        stats["ptr_filings"] += 1
        res = ptr_cache.get(row["DocID"], {})
        url = PTR_PDF.format(y=year, d=row["DocID"])
        if "r" not in res:
            stats["ptr_unreadable"] += 1
            m["trades"]["unreadable"] += 1
            continue
        filed = dt.date.fromisoformat(row["filed"])
        for tx in res["r"]:
            if tx["d"] < f"{first_year}-01-01" or tx["d"] > row["filed"]:
                continue
            y = m["trades"]["by_year"].setdefault(tx["d"][:4], {
                "transactions": 0, "stock": 0, "buys": 0, "sells": 0, "late": 0})
            y["transactions"] += 1
            if (filed - dt.date.fromisoformat(tx["d"])).days > 45:
                y["late"] += 1
            if tx["k"] == "ST":
                y["stock"] += 1
                y["buys" if tx["t"] == "P" else "sells"] += tx["t"] in ("P", "S")
                if tx["t"] == "P":
                    m["trades"]["purchases"].append({"date": tx["d"], "amount": tx["a"], "url": url})
        y = m["trades"]["by_year"].setdefault(row["filed"][:4], {
            "transactions": 0, "stock": 0, "buys": 0, "sells": 0, "late": 0})
        y["filings"] = y.get("filings", 0) + 1

    # --- annual reports: most recent original filing per member
    latest = {}
    for year in (TODAY.year - 2, TODAY.year - 1, TODAY.year):
        for row in fd_index(year):
            if row.get("FilingType") != "O":
                continue
            m = match_house(row, seats)
            if m and (m["id"] not in latest or row["filed"] > latest[m["id"]][1]["filed"]):
                latest[m["id"]] = (m, row, year)
    fetch_parsed([(r["DocID"], FD_PDF.format(y=y, d=r["DocID"])) for _, r, y in latest.values()],
                 fd_cache, parse_annual, "House annual reports")
    save_cache("house_annual.json", fd_cache)
    for m, row, year in latest.values():
        stats["annual_filings"] += 1
        res = fd_cache.get(row["DocID"], {}).get("r")
        if not res or not res["n_assets"]:
            stats["annual_unreadable"] += 1
            continue
        lo = res["assets_min"] - res["liab_max"]
        hi = res["assets_max"] - res["liab_min"]
        m["net_worth"] = {"min": lo, "max": hi, "mid": (lo + hi) // 2, "report_year": year,
                          "filed": row["filed"], "url": FD_PDF.format(y=year, d=row["DocID"]),
                          "assets": res["n_assets"], "liabilities": res["n_liab"],
                          "open_ended": res["open"]}
    return stats


# ---------------------------------------------------------------- rules
def cite(b):
    t = b["title"].strip().rstrip(".")
    if len(t) > 150:
        t = t[:147].rsplit(" ", 1)[0] + "..."
    return f'{b["label"]} ({t})'


def fmt_date(s):
    d = dt.date.fromisoformat(s[:10])
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def apply_rules(members, cfg, bills, votes, congress):
    by_id = {m["id"]: m for m in members}
    rules = cfg["rules"]

    # 1. backed a stock-trading ban, then bought stock
    r = rules["stock_ban_trader"]
    check = re.compile(r["title_check"], re.I)
    for m in members:
        if not m["trades"]:
            continue
        signed = []
        for bid in r["bills"]:
            b = bills.get(bid)
            if not b:
                continue
            if not check.search(b["all_titles"]):
                warn(f"{bid} title no longer looks like a stock-trading bill: {b['title']}")
                continue
            if m["id"] in b["backers"]:
                signed.append((b["backers"][m["id"]]["date"], b))
        if not signed:
            continue
        signed.sort(key=lambda x: x[0])
        when, b = signed[0]
        role = b["backers"][m["id"]]["role"]
        for p in sorted(m["trades"]["purchases"], key=lambda x: x["date"]):
            if p["date"] > when:
                m["findings"].append({
                    "rule": "stock_ban_trader", "date": p["date"],
                    "text": (f"Reported a stock purchase ({p['amount']}) dated {fmt_date(p['date'])}, "
                             f"after becoming a {role} of {cite(b)} on {fmt_date(when)}."),
                    "sources": [{"label": "Transaction report", "url": p["url"]},
                                {"label": b["label"], "url": b["url"] + "/cosponsors"}],
                })

    # 2. backs a term limit they have already passed
    r = rules["term_limit_overstay"]
    for bid in r["bills"]:
        b = bills.get(bid)
        if not b:
            continue
        for bio, info in b["backers"].items():
            m = by_id.get(bio)
            if not m or any(f["rule"] == "term_limit_overstay" for f in m["findings"]):
                continue
            done = m["house_terms_done"] if m["chamber"] == "house" else m["senate_terms_done"]
            limit = r["house_limit"] if m["chamber"] == "house" else r["senate_limit"]
            if done >= limit:
                body = "House" if m["chamber"] == "house" else "Senate"
                m["findings"].append({
                    "rule": "term_limit_overstay", "date": info["date"],
                    "text": (f"Became a {info['role']} of {b['label']}, which would limit members to "
                             f"{limit} {body} terms, on {fmt_date(info['date'])} while serving "
                             f"{body} term number {done + 1}."),
                    "sources": [{"label": b["label"], "url": b["url"] + "/cosponsors"},
                                {"label": "Service record",
                                 "url": f"https://bioguide.congress.gov/search/bio/{bio}"}],
                })

    # 3. voted Nay on passage of a bill they cosponsored
    for bio, rcs in votes["nays"].items():
        m = by_id[bio]
        for rc in rcs:
            b = bills.get(rc["bill_number"].lower())
            if not b or bio not in b["backers"]:
                continue
            info = b["backers"][bio]
            if info["date"] > rc["date"]:
                continue
            # Guard: if the bill's own backers broke against it in numbers, the text
            # was changed before the vote. Count only when at least two-thirds of the
            # backers who voted still voted Yea.
            casts = votes["passage"].get((rc["chamber"], rc["rollnumber"]), {})
            backing = [yea for who, yea in casts.items()
                       if who in b["backers"] and b["backers"][who]["date"] <= rc["date"]]
            if not backing or sum(backing) / len(backing) < OWN_BILL_MIN_YEA_SHARE:
                continue
            m["findings"].append({
                "rule": "nay_on_own_bill", "date": rc["date"],
                "text": (f"Voted Nay ({rc['vote_question']}) on {cite(b)} on "
                         f"{fmt_date(rc['date'])} after becoming its {info['role']} on {fmt_date(info['date'])}."),
                "sources": [{"label": "Roll call", "url": vote_url(congress, rc["chamber"], rc["session"],
                                                                   rc["clerk_rollnumber"], rc["date"])},
                            {"label": b["label"], "url": b["url"] + "/cosponsors"}],
            })

    # 4. curated, reviewed incidents
    for inc in load_curated():
        m = by_id.get(inc["bioguide"])
        if not m:
            warn(f"curated incident for {inc['bioguide']} skipped: not a current member")
            continue
        m["findings"].append({
            "rule": "curated", "date": inc["date"],
            "text": f"Stated position: {inc['stated']['text']} Contrary action: {inc['action']['text']}",
            "sources": [{"label": "Stated position", "url": inc["stated"]["source"]},
                        {"label": "Contrary action", "url": inc["action"]["source"]}],
        })


def load_curated():
    p = DATA / "curated" / "incidents.json"
    items = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    errors = []
    for i, inc in enumerate(items):
        where = f"incident {i + 1}"
        for key in ("bioguide", "date", "stated", "action", "reviewed_by"):
            if not inc.get(key):
                errors.append(f"{where}: missing {key}")
        for side in ("stated", "action"):
            s = inc.get(side) or {}
            if not s.get("text") or not str(s.get("source", "")).startswith("https://"):
                errors.append(f"{where}: {side} needs text and an https source")
        try:
            dt.date.fromisoformat(inc.get("date", ""))
        except ValueError:
            errors.append(f"{where}: date must be YYYY-MM-DD")
    if errors:
        raise SystemExit("curated incidents failed validation:\n  " + "\n  ".join(errors))
    return items


def score(members):
    """1 for no findings; everyone else ranked by points and spread across 2-10."""
    for m in members:
        per = {}
        for f in m["findings"]:
            per[f["rule"]] = per.get(f["rule"], 0) + 1
        m["by_rule"] = per
        m["count"] = len(m["findings"])
        m["points"] = round(sum(math.log2(1 + n) for n in per.values()), 3)
        m["findings"].sort(key=lambda f: f["date"], reverse=True)
    flagged = sorted((m for m in members if m["points"] > 0), key=lambda m: m["points"])
    n = len(flagged)
    for m in members:
        m["score"] = 1
    for i, m in enumerate(flagged):
        below = sum(1 for o in flagged if o["points"] < m["points"])
        same = sum(1 for o in flagged if o["points"] == m["points"])
        pct = (below + same / 2) / n
        m["score"] = min(10, 2 + int(pct * 9))
    ranked = sorted(members, key=lambda m: (-m["points"], -m["count"], m["last"]))
    last, rank = None, 0
    for i, m in enumerate(ranked, 1):
        if m["points"] != last:
            rank, last = i, m["points"]
        m["rank"] = rank


# ---------------------------------------------------------------- main
def main():
    if "--validate" in sys.argv:
        load_curated()
        print("curated incidents OK")
        return
    cfg = json.loads((ROOT / "config" / "rules.json").read_text(encoding="utf-8"))
    congress = congress_for(TODAY)
    log(f"refresh for {TODAY}, {congress}th Congress")

    members = load_roster()
    by_id = {m["id"]: m for m in members}
    log(f"roster: {len(members)} members")

    votes = load_votes(congress, by_id)
    log(f"votes: {votes['rollcalls']} roll calls through {votes['latest']}")

    wanted = set(cfg["rules"]["stock_ban_trader"]["bills"]) | set(cfg["rules"]["term_limit_overstay"]["bills"])
    for rcs in votes["nays"].values():
        for rc in rcs:
            bid = rc["bill_number"].lower()
            if re.fullmatch(r"(hr|s|hjres|sjres|hres|sres|hconres|sconres)\d+", bid):
                wanted.add(bid)
    bills = load_bills(congress, wanted)
    log(f"bills: {len(bills)} of {len(wanted)} loaded")

    disc = load_house_disclosures(members, cfg["first_trade_year"])
    apply_rules(members, cfg, bills, votes, congress)
    score(members)

    for m in members:
        if m["trades"]:
            del m["trades"]["purchases"]
    members.sort(key=lambda m: (m["last"], m["first"]))
    DATA.mkdir(exist_ok=True)
    (DATA / "members.json").write_text(json.dumps(members, indent=1, ensure_ascii=False), encoding="utf-8")
    meta = {
        "generated": TODAY.isoformat(), "congress": congress, "members": len(members),
        "votes_through": votes["latest"], "rollcalls": votes["rollcalls"],
        "first_trade_year": cfg["first_trade_year"], "disclosures": disc,
        "rules": {k: {kk: vv for kk, vv in v.items() if kk in ("label", "short", "description", "chambers")}
                  for k, v in cfg["rules"].items()},
        "rule_bills": {k: [{"label": bills[b]["label"], "title": bills[b]["title"], "url": bills[b]["url"]}
                           for b in v.get("bills", []) if b in bills]
                       for k, v in cfg["rules"].items()},
        "findings": sum(m["count"] for m in members),
        "warnings": warnings,
    }
    (DATA / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log(f"done: {meta['findings']} findings across {sum(1 for m in members if m['count'])} members")
    if len(members) < 500:
        raise SystemExit("roster looks truncated; refusing to publish")


if __name__ == "__main__":
    main()
