# Self-test for .github/workflows/git-health.yml (Dec 7 fix: re-pushed branches are kept, not a smoke failure).
# Run: python3 .github/scripts/test_git_health.py .github/workflows/git-health.yml  (needs pyyaml)
import yaml, json, io, os, sys, urllib.request, urllib.error, tempfile
y = yaml.safe_load(open(sys.argv[1]))
script = y["jobs"]["sweep"]["steps"][0]["run"]
def scenario(name, mode):
    state = {"feature": "aaa", "master": "m1"}
    deleted_calls = []
    class Resp(io.BytesIO):
        def __enter__(s): return s
        def __exit__(s,*a): pass
    def urlopen(req):
        u, m = req.full_url, req.get_method()
        path = u.split("api.github.com/")[1].split("?")[0]
        if m == "DELETE":
            deleted_calls.append(path)
            if mode != "delete_fails": state.pop("feature", None)
            if mode == "recreated_after": state["feature"] = "bbb"
            if mode == "stale_list": state["stale"] = True
            return Resp(b"")
        if path == "repos/o/r": return Resp(json.dumps({"default_branch": "master"}).encode())
        if path == "repos/o/r/branches":
            if "page=1" not in u: return Resp(b"[]")
            shown = dict((k, v) for k, v in state.items() if k != "stale")
            if state.get("stale"): shown["feature"] = "aaa"
            return Resp(json.dumps([{"name": k, "commit": {"sha": v}} for k, v in shown.items()]).encode())
        if path == "repos/o/r/pulls":
            return Resp(json.dumps([{"state": "closed", "merged_at": "x", "head": {"ref": "feature", "sha": "aaa", "repo": {"full_name": "o/r"}}}]).encode())
        if path == "repos/o/r/branches/feature":
            if mode == "repushed_before": state["feature"] = "ccc"
            if "feature" not in state or state["feature"] == "stale": raise urllib.error.HTTPError(u, 404, "nf", {}, None)
            return Resp(json.dumps({"commit": {"sha": state["feature"]}}).encode())
        raise AssertionError(path)
    urllib.request.urlopen = urlopen
    import time; time.sleep = lambda s: None
    summ = tempfile.mktemp()
    os.environ.update(GH_TOKEN="t", REPO="o/r", EVENT="pull_request", PR_REF="feature", PR_SHA="aaa", PR_REPO="o/r", DRY_RUN="false", GITHUB_STEP_SUMMARY=summ)
    code = 0
    try: exec(compile(script, "s", "exec"), {"__name__": "__main__"})
    except SystemExit as e: code = e.code or 0
    return code, deleted_calls, state
exp = {"normal": (0, 1), "repushed_before": (0, 0), "recreated_after": (0, 1), "delete_fails": (1, 1), "stale_list": (0, 1)}
ok = True
for mode, (want_code, want_dels) in exp.items():
    code, dels, st = scenario(mode, mode)
    good = code == want_code and len(dels) == want_dels
    ok &= good
    print("PASS" if good else "FAIL", mode, "exit", code, "deletes", len(dels), "branches", st)
sys.exit(0 if ok else 1)
