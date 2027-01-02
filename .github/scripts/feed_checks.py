#!/usr/bin/env python3
"""Pre-publish feed checks for nag-feeds (Phase 2, Scott Dec 6 10:06 PM).

Google Merchant Center, Meta and AI assistants fetch these files from main, so a bad file must never merge.
WILL DO: for each store feed (ss, bon):
  - Google TSV parses, has the required columns, at least MIN_CARS rows, unique VINs, every price > 0,
    links on the store's own site, dealership_name exactly "Sulphur Springs Dodge" / "Bonham Chrysler"
    and matching the row's store_code (Scott Dec 7 5:38 PM: each feed also lists the other store's cars,
    with that car's true store_code and dealership; every row still links to the feed's own site).
  - Listing CSV (ss_inventory.csv / bon_inventory.csv): days_on_market blank (no unit age in public files).
  - ChatGPT .jsonl.gz and AI .json parse; every item has a price and a url/link.
  - No old store names anywhere; status.txt has last_refresh.
MUST NOT DO: edit any file; pass a feed with fewer than MIN_CARS cars (that is how an empty pull wipes the ads).
Dry run: python3 .github/scripts/feed_checks.py   (same checks, read-only, prints the report)
"""
import csv, gzip, json, os, re, sys
MIN_CARS = 75  # floor lowered from 100 (Scott Jan 2 2027 6:33 AM CT: "Okay, change the floor to 75")
STORES = {"ss": ("Sulphur Springs Dodge", "ssdodge.com"), "bon": ("Bonham Chrysler", "bonhamchrysler.com")}
CODE_NAME = {"45766": "Sulphur Springs Dodge", "550": "Bonham Chrysler"}  # Merchant Center store codes
REQUIRED = ["id", "vin", "title", "link", "image_link", "price", "condition", "brand", "model", "year", "availability", "store_code", "dealership_name"]
OLD_NAME = re.compile(r"Nottingham (CDJR|Chrysler Dodge Jeep Ram)", re.I)
csv.field_size_limit(10**8)
problems = []
def bad(msg): problems.append(msg)

for tag, (name, domain) in STORES.items():
    f = f"{tag}.tsv"
    if not os.path.exists(f):
        bad(f"{f}: missing"); continue
    rows = list(csv.DictReader(open(f, encoding="utf-8"), delimiter="\t"))
    cols = rows[0].keys() if rows else []
    miss = [c for c in REQUIRED if c not in cols]
    if miss: bad(f"{f}: missing columns {miss}")
    if len(rows) < MIN_CARS: bad(f"{f}: only {len(rows)} cars (minimum {MIN_CARS}); do not publish a short feed")
    vins = [r.get("vin", "") for r in rows]
    if len(set(vins)) != len(vins): bad(f"{f}: duplicate VINs")
    for i, r in enumerate(rows, 2):
        m = re.match(r"^(\d+(\.\d+)?) USD$", r.get("price", "").strip())
        if not m or float(m.group(1)) <= 0: bad(f"{f}:{i}: price is not a positive 'NNNN USD' value"); 
        if domain not in r.get("link", ""): bad(f"{f}:{i}: link is not on {domain}")
        code = r.get("store_code", "").strip()
        if code not in CODE_NAME: bad(f"{f}:{i}: store_code {code!r} is not one of our stores {sorted(CODE_NAME)}")
        elif r.get("dealership_name", "") != CODE_NAME[code]: bad(f"{f}:{i}: dealership_name must be exactly \"{CODE_NAME[code]}\" for store_code {code}")
    inv = f"{tag}_inventory.csv"
    if os.path.exists(inv):
        irows = list(csv.DictReader(open(inv, encoding="utf-8")))
        if any((r.get("days_on_market") or "").strip() for r in irows): bad(f"{inv}: days_on_market must be blank (no unit age in public files)")
        if irows and any(r.get("seller_name") != name for r in irows): bad(f"{inv}: seller_name must be exactly \"{name}\"")
    gz = f"chatgpt_{tag}.jsonl.gz"
    if os.path.exists(gz):
        try:
            items = [json.loads(l) for l in gzip.open(gz, "rt", encoding="utf-8") if l.strip()]
            if len(items) < MIN_CARS: bad(f"{gz}: only {len(items)} items")
            if any(not i.get("price") or not i.get("url") for i in items): bad(f"{gz}: an item has no price or url")
        except Exception as e:
            bad(f"{gz}: does not parse ({str(e)[:60]})")
    aj = f"ai_{tag}.json"
    if os.path.exists(aj):
        try:
            d = json.load(open(aj, encoding="utf-8"))
            vs = d.get("vehicles", [])
            if len(vs) < MIN_CARS: bad(f"{aj}: only {len(vs)} vehicles")
            if any(k for v in vs for k in v if re.search(r"(^|_)(days|age|aged)(_|$)|days_on|in_stock_since|date_in_stock", k, re.I)): bad(f"{aj}: has a days/age field (no unit age in public files)")
        except Exception as e:
            bad(f"{aj}: does not parse ({str(e)[:60]})")

for f in os.listdir("."):
    if os.path.isfile(f) and f.endswith((".tsv", ".csv", ".json", ".txt")):
        if OLD_NAME.search(open(f, encoding="utf-8", errors="replace").read()): bad(f"{f}: old store name found")
if not os.path.exists("status.txt") or "last_refresh=" not in open("status.txt").read():
    bad("status.txt: missing last_refresh")

print(f"Feed checks: {len(problems)} problem(s)")
for p in problems[:50]:
    print("  PROBLEM:", p)
    if os.environ.get("GITHUB_ACTIONS"): print(f"::error::{p}")
sys.exit(1 if problems else 0)
