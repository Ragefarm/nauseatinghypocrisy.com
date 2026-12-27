# nauseatinghypocrisy.com

A league table for Congress. Every senator, representative and delegate gets a
player page with stats and a 1 to 10 hypocrisy score, and each party gets a team
page. The score counts documented cases where a member did the opposite of a
position they put their name to. The same rules run on every member of both
parties and every finding links to the public record behind it.

## How it works

`scripts/pipeline.py` pulls free public records, applies the rules in
`config/rules.json`, and writes `data/members.json` and `data/meta.json`.
`scripts/build.py` turns that data into static HTML in `public/`. A GitHub
Action runs both every Monday and commits the result. Cloudflare is connected
to this repository and deploys `public/` on every push to `main`.

Sources: the unitedstates/congress-legislators roster, Voteview roll-call
files, govinfo.gov bill status data, and House Clerk financial disclosures.
No API keys and no paid data.

## Run it locally

    pip install -r requirements.txt
    python scripts/pipeline.py      # about two minutes on first run, then incremental
    python scripts/build.py
    python -m http.server 8765 --directory public

## Changing the rules

Automated rules live in `config/rules.json` and `apply_rules()` in the
pipeline. A rule belongs here only if it can be applied to every member from
public records with no one deciding who deserves it. Reviewed, human-judged
incidents go in `data/curated/incidents.json` by pull request. See
`data/curated/README.md`.

## Corrections

Open an issue with the member's name and the source record. The full method
and its known limits are published at
[nauseatinghypocrisy.com/methodology](https://nauseatinghypocrisy.com/methodology/).
