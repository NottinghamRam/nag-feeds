#!/usr/bin/env python3
"""NAG repo checks (Phase 2, Scott Dec 6 10:06 PM). Runs on every pull request and push.

WILL DO: check only the files a change touches (added or modified), so old files never block new work:
  1. JSON files parse; CSV files parse.
  2. No UTF-8 byte-order mark (BOM) in text files.
  3. No file over 5 MB (big files go to OneDrive/Dropbox; the repo keeps a link).
  4. No secrets (private keys, API tokens) in added lines.
  5. No customer-data CSVs (columns like first_name, email, phone, address) - same rule as the spine loader.
  6. Old store names ("Nottingham CDJR ...") not added outside rule/history files.
  7. Brain lint (search.py --lint) when brain files change.
Test fixtures under tests/ may hold MADE-UP customer columns (they test the refusal logic).
MUST NOT DO: print a secret or customer value (only file:line and the rule); fail on files the change didn't touch;
  edit any file.
Dry run: python3 .github/scripts/nag_checks.py --all   (checks every tracked file, reports, exit 0)
"""
import csv, io, json, os, re, subprocess, sys

MAX_BYTES = 5 * 1024 * 1024
TEXT_EXT = {".md", ".json", ".csv", ".py", ".txt", ".html", ".yml", ".yaml", ".js", ".ts", ".tsv", ".sql", ".mmd"}
SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("AWS key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("OpenAI/Anthropic key", re.compile(r"\bsk-(ant-|proj-)?[A-Za-z0-9_\-]{32,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("Meta access token", re.compile(r"\bEAA[A-Za-z0-9]{100,}\b")),
    ("Supabase service key", re.compile(r"\beyJhbGciOi[A-Za-z0-9_\-]{30,}\.[A-Za-z0-9_\-]{30,}\.[A-Za-z0-9_\-]{20,}\b")),
]
NAME_COLS = re.compile(r"^(first[_ ]?name|last[_ ]?name|full[_ ]?name|customer[_ ]?name|buyer[_ ]?name|ssn|dob|date[_ ]?of[_ ]?birth)$", re.I)
CONTACT_COLS = re.compile(r"^(e-?mail|email[_ ]?address|phone|cell|mobile|home[_ ]?phone|customer[_ ]?phone|customer[_ ]?email)$", re.I)
EMAIL_VAL = re.compile(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", re.I)
PHONE_VAL = re.compile(r"^\D*(\d\D*){10,11}$")
STORE_PHONES = {"9038852600", "9035838877"}
OLD_NAME = re.compile(r"Nottingham (CDJR|Chrysler Dodge Jeep Ram) of (Sulphur Springs|Bonham)", re.I)
OLD_NAME_OK_PATHS = re.compile(r"^(docs/ai-overhaul/(brain|history|engineering|handoff)/|handoff/|AGENTS\.md|CLAUDE\.md|CURRENT\.md|coordination/|\.github/)")

def sh(*a):
    return subprocess.run(a, capture_output=True, text=True).stdout

def changed_files():
    base = os.environ.get("BASE_SHA") or ""
    if not base or set(base) == {"0"}:
        base = "HEAD~1"
    out = sh("git", "diff", "--name-only", "--diff-filter=AM", f"{base}...HEAD") or sh("git", "diff", "--name-only", "--diff-filter=AM", base, "HEAD")
    return base, [f for f in out.splitlines() if f]

def added_lines(base, path):
    diff = sh("git", "diff", "-U0", f"{base}...HEAD", "--", path) or sh("git", "diff", "-U0", base, "HEAD", "--", path)
    n = 0
    for line in diff.splitlines():
        m = re.match(r"^@@ -\S+ \+(\d+)", line)
        if m:
            n = int(m.group(1)); continue
        if line.startswith("+") and not line.startswith("+++"):
            yield n, line[1:]; n += 1

def main():
    all_mode = "--all" in sys.argv
    if all_mode:
        base, files = None, [f for f in sh("git", "ls-files").splitlines()]
    else:
        base, files = changed_files()
    problems = []
    brain_changed = False
    for f in files:
        if not os.path.isfile(f):
            continue
        ext = os.path.splitext(f)[1].lower()
        size = os.path.getsize(f)
        if f.startswith("docs/ai-overhaul/brain/"):
            brain_changed = True
        if size > MAX_BYTES:
            problems.append(f"{f}: file is {size//1048576} MB (limit 5 MB): store it in OneDrive/Dropbox and commit the link")
            continue
        if ext not in TEXT_EXT:
            continue
        raw = open(f, "rb").read()
        if raw.startswith(b"\xef\xbb\xbf"):
            problems.append(f"{f}: starts with a UTF-8 BOM (save as UTF-8 without BOM)")
        text = raw.decode("utf-8", errors="replace")
        if ext == ".json":
            try:
                json.loads(text.lstrip("﻿"))
            except Exception as e:
                problems.append(f"{f}: JSON does not parse ({str(e)[:80]})")
        if ext == ".csv" and not re.search(r"(^|/)tests?/", f):  # test fixtures hold made-up people on purpose
            try:
                rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
                header = rows[0] if rows else []
                bad = [h for h in header if NAME_COLS.match(h.strip())]
                for i, h in enumerate(header):
                    if CONTACT_COLS.match(h.strip()):
                        vals = [r[i] for r in rows[1:] if len(r) > i and r[i].strip()]
                        real = [v for v in vals if EMAIL_VAL.search(v) or (PHONE_VAL.match(v) and re.sub(r"\D", "", v)[-10:] not in STORE_PHONES)]
                        if real:
                            bad.append(h)
                if bad:
                    problems.append(f"{f}: CSV has customer-data columns {bad} (never commit customer data)")
            except Exception as e:
                problems.append(f"{f}: CSV does not parse ({str(e)[:80]})")
        lines = enumerate(text.splitlines(), 1) if all_mode else added_lines(base, f)
        for n, line in lines:
            for name, pat in SECRET_PATTERNS:
                if name == "Google API key" and ext in (".html", ".js"):
                    continue  # browser (Maps) keys in page code are public by design; restrict them in Google Cloud instead
                if pat.search(line):
                    problems.append(f"{f}:{n}: looks like a {name} (value not shown). Remove it and rotate the key")
            if OLD_NAME.search(line) and not OLD_NAME_OK_PATHS.match(f):
                problems.append(f"{f}:{n}: old store name; use only \"Sulphur Springs Dodge\" or \"Bonham Chrysler\"")
    if brain_changed and os.path.exists("docs/ai-overhaul/brain/search.py"):
        out = subprocess.run([sys.executable, "docs/ai-overhaul/brain/search.py", "--lint"], capture_output=True, text=True).stdout
        if "PROBLEM" in out:
            problems += ["brain lint: " + l.strip() for l in out.splitlines() if "PROBLEM" in l]
    print(f"NAG checks: {len(files)} file(s) checked, {len(problems)} problem(s){' (DRY RUN, --all)' if all_mode else ''}")
    for p in problems:
        print("  PROBLEM:", p)
        if os.environ.get("GITHUB_ACTIONS") and not all_mode:
            print(f"::error::{p}")
    if all_mode:
        return 0
    return 1 if problems else 0

if __name__ == "__main__":
    sys.exit(main())
