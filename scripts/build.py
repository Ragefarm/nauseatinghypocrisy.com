#!/usr/bin/env python3
"""Static site generator: data/members.json -> public/. Standard library only."""
import datetime as dt
import html
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "public"
SITE = "https://nauseatinghypocrisy.com"
REPO = "https://github.com/Ragefarm/nauseatinghypocrisy.com"
TEAMS = {"D": ("Democrats", "democrats"), "R": ("Republicans", "republicans")}

members = json.loads((ROOT / "data" / "members.json").read_text(encoding="utf-8"))
meta = json.loads((ROOT / "data" / "meta.json").read_text(encoding="utf-8"))
TRADE_YEAR = str(meta["first_trade_year"])
e = html.escape


def nice_date(s):
    d = dt.date.fromisoformat(s[:10])
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def money(n):
    sign = "-" if n < 0 else ""
    n = abs(n)
    if n >= 1e9:
        return f"{sign}${n / 1e9:.1f}B"
    if n >= 1e6:
        return f"{sign}${n / 1e6:.1f}M"
    if n >= 1e3:
        return f"{sign}${n / 1e3:.0f}K"
    return f"{sign}${n:,.0f}"


def stock_trades(m, year=None):
    if not m["trades"]:
        return None
    ys = m["trades"]["by_year"]
    return sum(v["stock"] for k, v in ys.items() if year in (None, k))


def page(path, title, desc, body, active=""):
    nav = [("/", "League", "home"), ("/players/", "Players", "players"),
           ("/democrats/", "Democrats", "D"), ("/republicans/", "Republicans", "R"),
           ("/methodology/", "Rulebook", "rules")]
    links = "".join(f'<a href="{h}"{" class=on" if k == active else ""}>{t}</a>' for h, t, k in nav)
    doc = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{SITE}{path}">
<meta property="og:title" content="{e(title)}"><meta property="og:description" content="{e(desc)}">
<meta property="og:type" content="website"><meta property="og:url" content="{SITE}{path}">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%230a0d12'/%3E%3Ctext x='16' y='23' font-family='Arial' font-weight='900' font-size='20' text-anchor='middle' fill='%23ffc531'%3ENH%3C/text%3E%3C/svg%3E">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@400;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/style.css">
</head><body>
<header class="top"><div class="wrap"><a class="brand" href="/">Nauseating<b>Hypocrisy</b></a><nav>{links}</nav></div></header>
<main class="wrap">
{body}
</main>
<footer><div class="wrap">
<p><b>Just the facts.</b> Every finding on this site is produced by a published rule applied the same way to every member of both parties, and links to the public record it came from. Nothing here is an allegation of illegal conduct. <a href="/methodology/">Read the rulebook.</a></p>
<p>Data refreshed {nice_date(meta["generated"])}. Votes through {nice_date(meta["votes_through"]) if meta["votes_through"] else "n/a"}. {meta["congress"]}th Congress. Found an error? <a href="{REPO}/issues">Report it</a> and it gets corrected in public. <a href="{REPO}">Source code and data</a>.</p>
</div></footer>
<script src="/app.js" defer></script>
</body></html>"""
    f = OUT / path.strip("/") / "index.html" if path.endswith("/") else OUT / path.strip("/")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(doc, encoding="utf-8")


def chip(m):
    return f'<span class="chip {m["party"]}">{m["party"]}</span>'


def pos(m):
    if m["chamber"] == "senate":
        return "SEN"
    return "REP" if m["voting"] else "DEL"


def cell(val, shown=None, cls=""):
    if val is None:
        return '<td class="na" data-v="">n/a</td>'
    return f'<td data-v="{val}"{f" class={cls}" if cls else ""}>{shown if shown is not None else val}</td>'


def roster_table(rows, team_col=True):
    head = ["<th>Rank</th>", '<th class="l">Player</th>']
    if team_col:
        head.append('<th class="l">Team</th>')
    head += ['<th class="l">Pos</th>', '<th class="l">State</th>', "<th>Seasons</th>", "<th>Est. net worth</th>",
             f"<th>Stock trades {TRADE_YEAR}+</th>", "<th>Votes missed</th>", "<th>Findings</th>",
             '<th aria-sort="descending">Score</th>']
    out = [f'<div class="scroll"><table class="sortable"><thead><tr>{"".join(head)}</tr></thead><tbody>']
    for m in sorted(rows, key=lambda m: (m["rank"], m["last"])):
        nw, tr, v = m["net_worth"], stock_trades(m), m["votes"]
        tds = [cell(m["rank"]),
               f'<td class="l" data-v="{e(m["last"])} {e(m["first"])}"><a href="/members/{m["slug"]}/">{e(m["name"])}</a></td>']
        if team_col:
            tds.append(f'<td class="l" data-v="{m["party"]}">{chip(m)}</td>')
        tds += [f'<td class="l" data-v="{pos(m)}">{pos(m)}</td>',
                f'<td class="l" data-v="{m["state"]}">{m["state"]}</td>',
                cell(m["years"]),
                cell(nw["mid"] if nw else None, money(nw["mid"]) if nw else None),
                cell(tr, f"{tr:,}" if tr is not None else None),
                cell(v["missed_pct"] if v else None, f'{v["missed_pct"]}%' if v else None),
                cell(m["count"]),
                f'<td data-v="{m["points"] + m["score"] * 1000}"><span class="sc s{m["score"]}">{m["score"]}</span></td>']
        out.append(f'<tr data-s="{e((m["name"] + " " + m["seat"]).lower())}" data-team="{m["team"]}" '
                   f'data-chamber="{m["chamber"]}" data-state="{m["state"]}">{"".join(tds)}</tr>')
    out.append("</tbody></table></div>")
    return "".join(out)


def team_stats(t):
    rows = [m for m in members if m["team"] == t]
    flagged = [m for m in rows if m["count"]]
    missed = [m["votes"]["missed_pct"] for m in rows if m["votes"] and m["voting"]]
    traders = [m for m in rows if (stock_trades(m) or 0) > 0]
    return {
        "rows": rows, "n": len(rows), "avg": sum(m["score"] for m in rows) / len(rows),
        "flagged": len(flagged), "flag_pct": 100 * len(flagged) / len(rows),
        "findings": sum(m["count"] for m in rows),
        "missed": sum(missed) / len(missed) if missed else 0,
        "trades": sum(stock_trades(m) or 0 for m in rows), "traders": len(traders),
        "years": sum(m["years"] for m in rows) / len(rows),
    }


def leaders(title, rows, fmt, note=""):
    lis = "".join(
        f'<li><i>{i}</i>{chip(m)}<a href="/members/{m["slug"]}/">{e(m["name"])}</a><b>{fmt(m)}</b></li>'
        for i, m in enumerate(rows, 1))
    return f'<div class="card leaders"><h3>{title}</h3><ol>{lis}</ol>{f"<p class=note>{note}</p>" if note else ""}</div>'


# ------------------------------------------------------------------ home
def build_home():
    ts = {t: team_stats(t) for t in TEAMS}
    cards = ""
    for t, (name, slug) in TEAMS.items():
        s = ts[t]
        cards += f"""<a class="card team-card bar-{t}" href="/{slug}/">
<h3>{name}</h3><div class="big">{s["avg"]:.2f} <small>avg score / 10</small></div>
<div class="kv"><div><b>{s["n"]}</b><span>Roster</span></div><div><b>{s["flagged"]}</b><span>Players flagged</span></div>
<div><b>{s["findings"]:,}</b><span>Findings</span></div><div><b>{s["missed"]:.1f}%</b><span>Avg votes missed</span></div>
<div><b>{s["trades"]:,}</b><span>Stock trades {TRADE_YEAR}+</span></div><div><b>{s["years"]:.1f}</b><span>Avg seasons</span></div></div></a>"""
    top = sorted(members, key=lambda m: (m["rank"], m["last"]))[:10]
    voters = [m for m in members if m["votes"] and m["voting"]]
    board = "".join([
        leaders("Hypocrisy leaders", top, lambda m: f'<span class="sc s{m["score"]}">{m["score"]}</span>',
                "Ranked by findings under the published rules."),
        leaders(f"Most stock trades, {TRADE_YEAR}+",
                sorted([m for m in members if stock_trades(m)], key=lambda m: -stock_trades(m))[:10],
                lambda m: f"{stock_trades(m):,}", "House only. Senate reports are not yet ingested."),
        leaders("Most votes missed", sorted(voters, key=lambda m: -m["votes"]["missed_pct"])[:10],
                lambda m: f'{m["votes"]["missed_pct"]}%', f'Share of roll calls missed in the {meta["congress"]}th Congress.'),
        leaders("Longest careers", sorted(members, key=lambda m: -m["years"])[:10],
                lambda m: f'{m["years"]:.0f} yrs', "Total years served in Congress, both chambers."),
        leaders("Highest estimated net worth",
                sorted([m for m in members if m["net_worth"]], key=lambda m: -m["net_worth"]["mid"])[:10],
                lambda m: money(m["net_worth"]["mid"]),
                "Midpoint of disclosed ranges. House only. See the rulebook for limits."),
        leaders("Most late-reported trades",
                sorted([m for m in members if m["trades"] and sum(y["late"] for y in m["trades"]["by_year"].values())],
                       key=lambda m: -sum(y["late"] for y in m["trades"]["by_year"].values()))[:10],
                lambda m: f'{sum(y["late"] for y in m["trades"]["by_year"].values()):,}',
                "Transactions reported more than 45 days after the trade date."),
    ])
    body = f"""<section class="hero"><div class="kicker">{meta["congress"]}th Congress &middot; Regular season</div>
<h1>Say one thing.<br>Do another.<br><span style="color:var(--gold)">We keep score.</span></h1>
<p class="lede">{meta["members"]} members of Congress, two teams, one rulebook. Every finding comes from a public record and a rule applied identically to both parties. No commentary and no lean.</p></section>
<h2>Standings <small>team averages on the 1 to 10 hypocrisy scale</small></h2>
<div class="grid g2">{cards}</div>
<h2>Stat leaders</h2><div class="grid g2">{board}</div>
<h2>The full league</h2><p class="note">{meta["findings"]:,} findings across {sum(1 for m in members if m["count"])} players so far. <a href="/players/">See every player</a> or read <a href="/methodology/">how the score works</a>.</p>"""
    page("/", "Nauseating Hypocrisy: the congressional hypocrisy league table",
         "Every senator and representative scored 1 to 10 on documented gaps between what they back and what they do. Public records only, the same rules for both parties.",
         body, "home")


# ------------------------------------------------------------------ players index
def build_players():
    states = sorted({m["state"] for m in members})
    opts = "".join(f"<option>{s}</option>" for s in states)
    body = f"""<section class="hero"><div class="kicker">All players</div><h1>The league</h1>
<p class="lede">Every sitting senator, representative and delegate. Click a column to sort.</p></section>
<div class="tools"><input id="q" type="search" placeholder="Search by name or state" aria-label="Search players">
<select name="team" aria-label="Team"><option value="">Both teams</option><option value="D">Democrats</option><option value="R">Republicans</option></select>
<select name="chamber" aria-label="Chamber"><option value="">Both chambers</option><option value="senate">Senate</option><option value="house">House</option></select>
<select name="state" aria-label="State"><option value="">All states</option>{opts}</select>
<span class="note" id="count" style="align-self:center">{len(members)} shown</span></div>
{roster_table(members)}"""
    page("/players/", "All players | Nauseating Hypocrisy",
         "Sortable table of every member of Congress with hypocrisy score, years of service, net worth, stock trades and missed votes.",
         body, "players")


# ------------------------------------------------------------------ team pages
def build_team(t):
    name, slug = TEAMS[t]
    s, o = team_stats(t), team_stats("R" if t == "D" else "D")
    oname = TEAMS["R" if t == "D" else "D"][0]
    dist = [sum(1 for m in s["rows"] if m["score"] == i) for i in range(1, 11)]
    peak = max(dist)
    bars = "".join(f'<div style="height:{max(2, 100 * d / peak):.0f}%"><b>{d}</b></div>' for d in dist)
    ind = sum(1 for m in s["rows"] if m["party"] == "I")
    stats = [("Avg hypocrisy score", f'{s["avg"]:.2f}', f'{oname}: {o["avg"]:.2f}'),
             ("Players flagged", f'{s["flag_pct"]:.0f}%', f'{s["flagged"]} of {s["n"]}. {oname}: {o["flag_pct"]:.0f}%'),
             ("Total findings", f'{s["findings"]:,}', f'{oname}: {o["findings"]:,}'),
             ("Avg votes missed", f'{s["missed"]:.1f}%', f'{oname}: {o["missed"]:.1f}%'),
             (f"Stock trades {TRADE_YEAR}+", f'{s["trades"]:,}', f'{s["traders"]} House players trading. {oname}: {o["trades"]:,}'),
             ("Avg seasons served", f'{s["years"]:.1f}', f'{oname}: {o["years"]:.1f}')]
    grid = "".join(f'<div class="stat"><span>{a}</span><b>{b}</b><em>{c}</em></div>' for a, b, c in stats)
    body = f"""<section class="hero bar-{t}" style="padding-top:36px"><div class="kicker">Team page</div><h1>{name}</h1>
<p class="lede">{s["n"]} players on the roster{f", including {ind} independents who caucus with the team" if ind else ""}. Scores are relative to the whole league, not just this team, so the two team pages are directly comparable.</p></section>
<h2>Team stats</h2><div class="grid g4">{grid}</div>
<h2>Score distribution <small>players at each score, 1 (no findings) to 10</small></h2>
<div class="card"><div class="dist">{bars}</div><div class="distx">{"".join(f"<span>{i}</span>" for i in range(1, 11))}</div></div>
<h2>Roster <small>most findings first</small></h2>{roster_table(s["rows"], team_col=bool(ind))}"""
    page(f"/{slug}/", f"{name} | Nauseating Hypocrisy",
         f"Hypocrisy scores and stats for every {name[:-1]} in Congress, measured with the same rules applied to both parties.", body, t)


# ------------------------------------------------------------------ player pages
def build_member(m):
    rules = meta["rules"]
    team_name, team_slug = TEAMS[m["team"]]
    team_rows = sorted((x for x in members if x["team"] == m["team"]), key=lambda x: x["rank"])
    team_rank = 1 + sum(1 for x in team_rows if x["points"] > m["points"])
    v, nw, tr = m["votes"], m["net_worth"], m["trades"]
    initials = (m["first"][:1] + m["last"][:1]).upper()
    meter = "".join(f'<i class="{"on" if i <= m["score"] else ""}"></i>' for i in range(1, 11))

    stats = [("Seasons", f'{m["years"]:.1f}', f'In Congress since {m["since"][:4]}. Current term ends {m["term_ends"][:4]}.')]
    if nw:
        rng = (f'At least {money(nw["min"])}. One or more holdings exceed the top disclosure band.' if nw["open_ended"]
               else f'Disclosed range {money(nw["min"])} to {money(nw["max"])}.')
        stats.append(("Est. net worth", money(nw["mid"]),
                      f'{rng} <a href="{nw["url"]}" rel="noopener">{nw["report_year"]} annual report</a>'))
    else:
        why = "Senate disclosures are not yet ingested." if m["chamber"] == "senate" else "No machine-readable annual report on file."
        stats.append(("Est. net worth", "n/a", why))
    if tr is not None:
        y = tr["by_year"].get(TRADE_YEAR, {})
        extra = f' {tr["unreadable"]} paper filing(s) could not be read.' if tr["unreadable"] else ""
        stats.append((f"Stock trades {TRADE_YEAR}", f'{y.get("stock", 0):,}',
                      f'{y.get("buys", 0):,} buys, {y.get("sells", 0):,} sells across {y.get("filings", 0)} reports.{extra}'))
        late = sum(x["late"] for x in tr["by_year"].values())
        stats.append(("Late-reported trades", f"{late:,}", "Reported more than 45 days after the trade date."))
    else:
        stats.append((f"Stock trades {TRADE_YEAR}", "n/a", "Senate transaction reports are not yet ingested."))
    if v:
        stats.append(("Votes cast", f'{v["cast"]:,}', f'Of {v["eligible"]:,} roll calls in the {meta["congress"]}th Congress.'))
        stats.append(("Votes missed", f'{v["missed_pct"]}%', f'{v["missed"]:,} roll calls with no vote recorded.'))
    else:
        stats.append(("Votes cast", "n/a", "No roll-call votes on record this Congress."))
    stats.append(("Findings", f'{m["count"]:,}', "Times the record contradicts a position the member backed."))
    stats.append(("League rank", f'#{m["rank"]}', f'Of {len(members)}. #{team_rank} of {len(team_rows)} on the {team_name}.'))
    grid = "".join(f'<div class="stat"><span>{a}</span><b>{b}</b><em>{c}</em></div>' for a, b, c in stats)

    if tr and len(tr["by_year"]) > 0:
        rows = "".join(
            f'<tr><td class="l">{yr}</td><td>{y["stock"]:,}</td><td>{y["buys"]:,}</td><td>{y["sells"]:,}</td>'
            f'<td>{y["transactions"]:,}</td><td>{y.get("filings", 0)}</td><td>{y["late"]:,}</td></tr>'
            for yr, y in sorted(tr["by_year"].items()))
        trades = (f'<h2>Trades by season <small>from House Periodic Transaction Reports, {TRADE_YEAR} onward</small></h2>'
                  f'<div class="scroll"><table><thead><tr><th class="l">Year</th><th>Stock trades</th><th>Buys</th><th>Sells</th>'
                  f'<th>All transactions</th><th>Reports filed</th><th>Reported late</th></tr></thead><tbody>{rows}</tbody></table></div>'
                  f'<p class="note">Reports cover the member, spouse and dependent children. Stock trades are transactions in individual stocks. All transactions also includes bonds, funds, options and other assets.</p>')
    else:
        trades = ""

    def card(f):
        src = "".join(f'<a href="{e(s["url"])}" rel="noopener">{e(s["label"])} &rarr;</a>' for s in f["sources"])
        return (f'<div class="finding"><div class="tag">{e(rules[f["rule"]]["short"])} &middot; {nice_date(f["date"])}</div>'
                f'<p>{e(f["text"])}</p><div class="src">{src}</div></div>')

    if m["findings"]:
        summary = ", ".join(f'{n} &times; {e(rules[r]["label"].lower())}' for r, n in
                            sorted(m["by_rule"].items(), key=lambda x: -x[1]))
        shown = "".join(card(f) for f in m["findings"][:12])
        rest = m["findings"][12:]
        more = (f'<details class="more"><summary>Show {len(rest)} more</summary>{"".join(card(f) for f in rest)}</details>'
                if rest else "")
        findings = f'<p class="note">{summary}.</p>{shown}{more}'
    else:
        findings = ('<div class="card"><p style="margin:0">No findings under the current rules. That is a statement about '
                    'these specific tests, which are listed in the <a href="/methodology/">rulebook</a>, and nothing more.</p></div>')

    site = f' &middot; <a href="{e(m["website"])}" rel="noopener">Official site</a>' if m.get("website") else ""
    body = f"""<section class="player bar-{m["team"]}">
<div class="photo">{initials}<img src="{m["photo"]}" alt="Official portrait of {e(m["name"])}" loading="lazy" onerror="this.remove()"></div>
<div><div class="kicker"><a href="/{team_slug}/" style="text-decoration:none">{team_name}</a></div><h1>{e(m["name"])}</h1>
<div class="meta">{chip(m)}<span>{m["title"]}</span><span>{e(m["seat"])}</span></div>
<p class="note">Bioguide ID {m["id"]}{site}</p></div>
<div class="scorebox"><div class="lab">Hypocrisy score</div><div class="n">{m["score"]}<small>/10</small></div>
<div class="meter">{meter}</div><div class="lab">League rank #{m["rank"]}</div></div></section>
<h2>Player stats</h2><div class="grid g4">{grid}</div>
<h2>Findings <small>{m["count"]} on record</small></h2>{findings}
{trades}"""
    page(f'/members/{m["slug"]}/', f'{m["name"]} ({m["party"]}-{m["state"]}) hypocrisy score: {m["score"]}/10 | Nauseating Hypocrisy',
         f'{m["title"]} {m["name"]} of {m["seat"]}: hypocrisy score {m["score"]} of 10, {m["count"]} findings, {m["years"]:.0f} years in Congress. Sourced from public records.',
         body, m["team"])


# ------------------------------------------------------------------ rulebook
def build_rules():
    d = meta["disclosures"]
    sections = ""
    for key, r in meta["rules"].items():
        n = sum(m["by_rule"].get(key, 0) for m in members)
        who = {t: sum(1 for m in members if m["team"] == t and m["by_rule"].get(key)) for t in TEAMS}
        bills = meta["rule_bills"].get(key) or []
        bl = ("<p>Bills covered: " + ", ".join(f'<a href="{b["url"]}">{e(b["label"])}</a>' for b in bills) + ".</p>") if bills else ""
        sections += (f'<h3>{e(r["label"])}</h3><p>{e(r["description"])}</p><p><b>Coverage:</b> {e(r["chambers"])} '
                     f'<b>Current tally:</b> {n:,} findings across {who["D"]} Democrats and {who["R"]} Republicans.</p>{bl}')
    body = f"""<section class="hero"><div class="kicker">Rulebook</div><h1>How the score works</h1>
<p class="lede">The same tests, run the same way, on every member of both parties. This page is the entire method. There is nothing else behind the curtain.</p></section>
<div class="prose">
<h2>What counts as a finding</h2>
<p>A finding is one instance where the public record shows a member doing the opposite of a position they formally put their name to. Speeches, tweets and campaign rhetoric are not scored by machine, because deciding what a politician "really stands for" from rhetoric requires judgment. The automated rules only use positions a member took on the record: bills they sponsored or cosponsored. Each rule is listed below with its exact test.</p>
{sections}
<h2>The 1 to 10 score</h2>
<p>A member with no findings scores 1. For everyone else, each rule contributes log2(1 + number of findings) points, so the hundredth stock purchase adds far less than the first and no single rule can run away with the scale. Members with points are then ranked against each other and spread across 2 through 10 by percentile. The score is relative: it says where a member sits in the league this week, and it moves as other members' records change.</p>
<h2>Player stats</h2>
<p><b>Seasons</b> is total time served in Congress across both chambers. <b>Votes cast and missed</b> count every roll call in the current Congress on which the member was eligible to vote. The record does not say why a vote was missed, so illness, family leave and travel all look the same. <b>Stock trades</b> are transactions in individual stocks reported on House Periodic Transaction Reports with a trade date in {TRADE_YEAR} or later. <b>Late-reported trades</b> were filed more than 45 days after the trade date, the outer deadline in the STOCK Act. <b>Estimated net worth</b> is the midpoint of the value ranges on the member's most recent annual financial disclosure, assets minus liabilities.</p>
<h2>Known limits</h2>
<ul>
<li>Senate financial disclosures are not yet ingested, so senators show no trades or net worth and cannot be flagged under the stock-trading rule. This affects both parties equally but does make senators look cleaner than House members on that rule.</li>
<li>Net worth is a rough estimate. Disclosures report wide value bands, exclude primary residences and federal retirement accounts, and are read by software. Always check the linked filing. Of {d["annual_filings"]} House annual reports on file, {d["annual_unreadable"]} were paper or unreadable and are shown as n/a.</li>
<li>{d["ptr_unreadable"]} of {d["ptr_filings"]} House transaction reports were filed on paper and could not be read by software. Trades on those reports are not counted.</li>
<li>The rule set is short on purpose. A rule is only added if it can be applied to all {meta["members"]} members from public records without anyone deciding who deserves it. More rules are planned, including members who vote against a spending bill and then request earmarks from it.</li>
<li>A finding is a fact about the record. It is not a claim about motive, and it is never a claim that anyone broke the law.</li>
</ul>
<h2>Sources</h2>
<ul>
<li>Roster and service history: <a href="https://github.com/unitedstates/congress-legislators">unitedstates/congress-legislators</a></li>
<li>Roll-call votes: <a href="https://voteview.com/data">Voteview</a>, compiled from House Clerk and Senate records, with each finding linked to the official roll call</li>
<li>Sponsors and cosponsors: <a href="https://www.govinfo.gov/bulkdata/BILLSTATUS">govinfo.gov bill status data</a> from the Government Publishing Office</li>
<li>Trades and net worth: <a href="https://disclosures-clerk.house.gov/FinancialDisclosure">House Clerk financial disclosures</a></li>
</ul>
<h2>Corrections</h2>
<p>If a record is wrong, <a href="{REPO}/issues">open an issue</a> with the member's name and the source. Corrections are made in public and the change history is permanent. The <a href="{REPO}">code and data</a> behind every number are open for anyone to check. Data refreshes every Monday.</p>
</div>"""
    page("/methodology/", "Rulebook: how the hypocrisy score works | Nauseating Hypocrisy",
         "The exact rules, data sources and limits behind every score. The same tests applied to every member of both parties.",
         body, "rules")


def main():
    # ignore_errors: OneDrive and local preview servers can hold locks on Windows
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(exist_ok=True)
    for f in (ROOT / "static").iterdir():
        shutil.copy(f, OUT / f.name)
    build_home()
    build_players()
    for t in TEAMS:
        build_team(t)
    for m in members:
        build_member(m)
    build_rules()
    page("/404.html", "Not found | Nauseating Hypocrisy", "Page not found.",
         '<section class="hero"><div class="kicker">404</div><h1>No such player</h1>'
         '<p class="lede">That page is not on the roster. <a href="/players/" style="color:var(--gold)">Browse the league.</a></p></section>')
    urls = ["/", "/players/", "/democrats/", "/republicans/", "/methodology/"] + [f'/members/{m["slug"]}/' for m in members]
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{SITE}{u}</loc><lastmod>{meta['generated']}</lastmod></url>\n" for u in urls)
        + "</urlset>\n", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE}/sitemap.xml\n", encoding="utf-8")
    print(f"built {len(urls) + 1} pages into {OUT}")


if __name__ == "__main__":
    main()
