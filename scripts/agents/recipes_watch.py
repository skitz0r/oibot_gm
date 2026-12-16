"""Weekly recipe check (Mac mini): re-import the game's recipe list and item facts from Blizzard and open a pull request
when they differ from what main holds.

    uv run python scripts/agents/recipes_watch.py [--profile forever] [--no-pr]

Blizzard hotfixes recipes without changing the build number (the Dec 11 2026 flask change kept 1.60.1_70399), so this
compares the files' CONTENTS, never the header. Works in a throwaway git worktree on origin/main with an empty response
cache, so the checkout the bot runs from is never touched; runs both importers with this checkout's .env; nothing changed
→ the worktree goes and nothing is pushed. Otherwise: a branch `recipes-refresh-<date>`, one commit, a push and
`gh pr create` (with --no-pr: the branch stays local). The PR body names the changed recipes and items, and the
hotfixes.yaml entries Blizzard now matches (delete those). Status: out/agents/recipes.json. Prints no secrets.
Installed by `sh scripts/agents/install.sh recipes` (plist gg.earlyandoften.oibot.recipes, Mondays 6:00 AM local)."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import yaml
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
STATUS = ROOT / "out" / "agents" / "recipes.json"
LIST_MAX = 40  # names listed per kind in the PR body; the rest are counted


def sh(*cmd: str, cwd: Path, env: dict | None = None) -> subprocess.CompletedProcess:
    print("›", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True)


def need(p: subprocess.CompletedProcess, what: str) -> subprocess.CompletedProcess:
    if p.returncode != 0:
        raise RuntimeError(f"{what} failed: {(p.stderr or p.stdout).strip()[-400:]}")
    return p


def rows(path: Path, key: str) -> dict[int, dict]:
    doc = yaml.safe_load(path.read_text()) if path.exists() else {}
    return {int(r["id"]): r for r in ((doc or {}).get(key) or [])}


def changed(old: dict[int, dict], new: dict[int, dict]) -> tuple[list[str], list[str], list[str]]:
    """(changed, added, gone) names, comparing every row's contents."""
    return ([str(new[i]["name"]) for i in sorted(old.keys() & new.keys()) if old[i] != new[i]],
            [str(new[i]["name"]) for i in sorted(new.keys() - old.keys())],
            [str(old[i]["name"]) for i in sorted(old.keys() - new.keys())])


def caught_up(fixes: Path, recipes: dict[int, dict], items: dict[int, dict]) -> list[str]:
    """hotfixes.yaml entries the fresh import already says: Blizzard has caught up, so the entry can go."""
    doc = (yaml.safe_load(fixes.read_text()) or {}) if fixes.exists() else {}
    out = []
    for r in doc.get("recipes") or []:
        got = recipes.get(int(r["id"]), {}).get("reagents") or []
        want = [{"id": int(x["id"]), "quantity": int(x["quantity"])} for x in r.get("reagents") or []]
        if want and [{"id": int(x["id"]), "quantity": int(x["quantity"])} for x in got] == want:
            out.append(f"recipe {r.get('name', r['id'])}")
    for it in doc.get("items") or []:
        if it.get("use") and items.get(int(it["id"]), {}).get("use") == it["use"]:
            out.append(f"item {it.get('name', it['id'])}")
    return out


def listing(title: str, names: list[str]) -> list[str]:
    if not names:
        return []
    more = f" and {len(names) - LIST_MAX} more" if len(names) > LIST_MAX else ""
    return [f"**{title}** ({len(names)}): " + ", ".join(names[:LIST_MAX]) + more]


def status(state: str, result: str, started: str) -> None:
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps({"state": state, "started": started, "finished": datetime.now().astimezone().isoformat(timespec="seconds"),
                                  "result": result}, indent=1))


def run(profile: str, pr: bool) -> str:
    env = {**os.environ, **{k: v for k, v in dotenv_values(ROOT / ".env").items() if v is not None}}
    env.pop("VIRTUAL_ENV", None)
    today = date.today().isoformat()
    branch = f"recipes-refresh-{today}"
    tmp = Path(tempfile.mkdtemp(prefix="oibot-recipes-"))
    wt = tmp / "wt"
    need(sh("git", "fetch", "origin", "main", cwd=ROOT), "git fetch")
    need(sh("git", "worktree", "add", "-B", branch, str(wt), "origin/main", cwd=ROOT), "git worktree add")
    keep = False  # the branch stays once it holds a commit
    try:
        prof = Path("profiles") / profile
        before_r, before_i = rows(wt / prof / "recipes.yaml", "recipes"), rows(wt / prof / "item_facts.yaml", "items")
        # this checkout's interpreter runs the worktree's scripts (they put the worktree's src first on sys.path);
        # the worktree's out/ is empty, so the importer's response cache starts fresh
        imp = need(sh(sys.executable, "scripts/import_recipes.py", "--profile", profile, cwd=wt, env=env), "import_recipes")
        need(sh(sys.executable, "scripts/import_item_facts.py", "--profile", profile, cwd=wt, env=env), "import_item_facts")
        after_r, after_i = rows(wt / prof / "recipes.yaml", "recipes"), rows(wt / prof / "item_facts.yaml", "items")
        rc, ra, rg = changed(before_r, after_r)
        ic, ia, ig = changed(before_i, after_i)
        stale = caught_up(wt / prof / "hotfixes.yaml", after_r, after_i)
        left_out = [ln.removeprefix("left out: ") for ln in imp.stdout.splitlines() if ln.startswith("left out: ")]
        if not (rc or ra or rg or ic or ia or ig):
            return "Blizzard's recipes and items match main." + (f" {len(stale)} hotfix entries can go." if stale else "")
        need(sh("git", "add", str(prof / "recipes.yaml"), str(prof / "item_facts.yaml"), cwd=wt), "git add")
        head = f"{len(rc) + len(ra) + len(rg)} recipes and {len(ic) + len(ia) + len(ig)} items differ from Blizzard"
        msg = f"Refresh recipes and item facts from Blizzard ({today})\n\n{head}; re-imported by scripts/agents/recipes_watch.py.\n"
        need(sh("git", "commit", "-q", "-m", msg, cwd=wt), "git commit")
        keep = True
        if not pr:
            return f"{head}. Branch {branch} committed locally (--no-pr)."
        need(sh("git", "push", "-u", "origin", branch, cwd=wt), "git push")
        body = "\n\n".join([
            f"The weekly re-import from Blizzard's game data API found that {head}.",
            *listing("Recipes changed", rc), *listing("Recipes added", ra), *listing("Recipes gone", rg),
            *listing("Items changed", ic), *listing("Items added", ia), *listing("Items gone", ig),
            *listing("Reagents Blizzard sent with quantity 0 (left out)", left_out),
            *listing("hotfixes.yaml entries Blizzard now matches (delete them)", stale),
            "Data only: no code changes. Review the diff, then merge and restart the bot to pick it up.",
        ])
        p = need(sh("gh", "pr", "create", "--base", "main", "--head", branch,
                    "--title", f"Refresh recipes from Blizzard ({today})", "--body", body, cwd=wt), "gh pr create")
        return f"{head}. Pull request {p.stdout.strip().splitlines()[-1] if p.stdout.strip() else branch}."
    finally:
        sh("git", "worktree", "remove", "--force", str(wt), cwd=ROOT)
        shutil.rmtree(tmp, ignore_errors=True)
        if not keep:
            sh("git", "branch", "-D", branch, cwd=ROOT)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", default="forever")
    ap.add_argument("--no-pr", action="store_true", help="commit on a local branch; no push, no pull request")
    a = ap.parse_args()
    started = datetime.now().astimezone().isoformat(timespec="seconds")
    status("running", "", started)
    try:
        result = run(a.profile, pr=not a.no_pr)
    except Exception as e:  # noqa: BLE001 — the status file says what failed; the log has the step
        status("failed", str(e), started)
        print(f"failed: {e}", flush=True)
        return 1
    status("idle", result, started)
    print(result, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
