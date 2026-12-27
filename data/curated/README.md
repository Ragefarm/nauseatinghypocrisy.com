# Curated incidents

`incidents.json` holds the only findings on the site that involve human judgment.
Nothing in it publishes until a pull request is reviewed and merged.

Each entry pairs a stated position with a contrary action, and each side needs
its own public `https://` source. The validator rejects anything else.

```json
{
  "bioguide": "X000000",
  "date": "2026-03-14",
  "stated": {
    "text": "Said in a floor speech that members should never trade individual stocks.",
    "source": "https://www.congress.gov/congressional-record/..."
  },
  "action": {
    "text": "Reported purchasing shares of a defense contractor eleven days later.",
    "source": "https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/..."
  },
  "reviewed_by": "github-username"
}
```

House rules for reviewers. State what the record shows and nothing about motive.
Quote or closely paraphrase the stated position so a reader can verify it at the
source. Prefer primary sources (Congressional Record, official filings, roll
calls, the member's own website) over news coverage. Apply the same bar to both
parties, and if you would not add the mirror-image entry for the other side, do
not add this one. `date` is the date of the contrary action.
