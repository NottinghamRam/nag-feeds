#!/usr/bin/env python3
"""Self-test for nag_checks.py: every MUST-NOT rule has a case that must fail, plus a clean case that must pass."""
import os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, "nag_checks.py")

def run(files):
    d = tempfile.mkdtemp()
    g = lambda *a: subprocess.run(["git", *a], cwd=d, capture_output=True, text=True, check=True)
    g("init", "-q"); g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    for name, body in files.items():
        p = os.path.join(d, name); os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(body if isinstance(body, bytes) else body.encode())
    g("add", "-A"); g("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "t")
    r = subprocess.run([sys.executable, CHECK], cwd=d, capture_output=True, text=True, env={**os.environ, "BASE_SHA": "HEAD~1", "GITHUB_ACTIONS": ""})
    return r.returncode, r.stdout

# Fake secrets are built from pieces so this file never trips the scanner itself.
AWS = "AKIA" + "ABCDEFGHIJKLMNOP"
PEM = "-----BEGIN RSA " + "PRIVATE KEY-----"
MAPS = "AIza" + "SyA1234567890abcdefghijklmnopqrstuvw"
CASES = [  # (name, files, should_fail)
    ("clean files pass", {"a.json": '{"a": 1}', "b.csv": "store,leads\nSS,4\n", "c.md": "Sulphur Springs Dodge"}, False),
    ("bad JSON fails", {"a.json": '{"a":1,}'}, True),
    ("BOM fails", {"a.md": b"\xef\xbb\xbfhello"}, True),
    ("big file fails", {"big.txt": "x" * (5 * 1024 * 1024 + 10)}, True),
    ("AWS key fails", {"k.py": 'k = "' + AWS + '"'}, True),
    ("private key fails", {"k.txt": PEM}, True),
    ("customer name column fails", {"c.csv": "first_name,x\nPat,1\n"}, True),
    ("customer email values fail", {"c.csv": "email,x\npat@example.com,1\n"}, True),
    ("made-up fixture under tests/ passes", {"spine/tests/samples/sales_pii.csv": "Buyer Name,x\nTest Person,1\n"}, False),
    ("phone COUNT column passes", {"c.csv": "store,phone,total\nSS,12,40\n"}, False),
    ("store phone passes", {"c.csv": "store,phone\nSS,903-885-2600\n"}, False),
    ("old store name fails on a page", {"page.md": "Nottingham CDJR of Bonham"}, True),
    ("old store name allowed in brain rules", {"docs/ai-overhaul/brain/RULES-X.md": 'Never write "Nottingham CDJR of Bonham"'}, False),
    ("public Maps key in HTML passes", {"p.html": "<script src='https://maps.googleapis.com/x?key=" + MAPS + "'></script>"}, False),
]
bad = 0
for name, files, should_fail in CASES:
    code, out = run(files)
    ok = (code != 0) == should_fail
    leaked = AWS in out or "pat@example.com" in out
    if not ok or leaked:
        bad += 1
        print(f"FAIL: {name} (exit {code}{', value leaked in output' if leaked else ''})\n{out}")
    else:
        print(f"ok:   {name}")
print(f"{len(CASES) - bad}/{len(CASES)} self-tests passed")
sys.exit(1 if bad else 0)
