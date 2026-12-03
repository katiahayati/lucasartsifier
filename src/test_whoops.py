"""Functional: the Whoops! pass goes into every game's patch project, and what comes out
compiles and loads.

For each game on this machine: assemble its patch project from the decompiled scripts (no model
is built), run `whoops.install`, compile, and emit the files it touched. Checked:

  * the pass applies -- it refuses a whole game rather than half-edit it;
  * every death box the pass found carries the button and its case, and there are as many
    boxes as the rig checks of 2026-12-02 saw (docs/WHOOPS-DESIGN.md, "As built");
  * the User class records before every command it hands on;
  * each edited script compiles, and on the games that keep objects in a separate heap the
    script/heap pair passes the interpreter's loader check.

What this does NOT check is behaviour: that a recording is made, that the box shows the button,
that pressing it puts the game back. That was done on the rig, by hand-written probes.

    python3 src/test_whoops.py [game ...]
"""
import dataclasses
import os
import re
import subprocess
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))

import config                                                            # noqa: E402
import ir as I                                                           # noqa: E402
import patcher as P                                                      # noqa: E402
import whoops as W                                                       # noqa: E402

# game -> (death boxes, command hooks), as seen working on the rig
EXPECT = {"LSL2": (1, 3), "KQ4": (1, 3), "kq5": (1, 2), "kq5plain": (1, 2),
          "KQ6": (4, 2), "dagger": (1, 2), "gk1": (1, 2)}
FAILED = []


def check(name, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", name, ("  -- " + detail) if (detail and not ok) else ""))
    if not ok:
        FAILED.append(name)


def cfg_of(game):
    if game == "kq5plain":
        swept = config.sweep_config("kq5plain")
        folder = os.path.join(_ROOT, "build", "share", "stock", "Kings Quest 5")
        return dataclasses.replace(swept, resource_dir=folder) if swept and os.path.isdir(folder) else None
    return config.by_name(game)


def run_game(game):
    cfg = cfg_of(game)
    if cfg is None or not os.path.exists(cfg.ir_path) or not os.path.isdir(cfg.resource_dir):
        print("  [SKIP] %s: not on this machine" % game)
        return
    dest = os.path.join(_ROOT, "build", "whoops-test", game, "patch_project")
    out_dir = os.path.join(_ROOT, "build", "whoops-test", game, "patch")
    ir = I.load_ir(cfg.ir_path)
    P.configure(ir)
    nums = P.assemble(dest, cfg)
    titles = {n: t for t, n in nums.items()}
    rows = W.install(dest, titles, ir)
    applied = [r for r in rows if r["applied"]]
    check("%s: the pass applies" % game, len(applied) == len(rows) and len(rows) >= 2,
          "; ".join(r.get("why", "") for r in rows if not r["applied"]))
    if len(applied) != len(rows):
        return
    touched = sorted(r["title"] for r in applied)
    src = {t: open(os.path.join(dest, "src", t + ".sc"), errors="replace").read() for t in touched}
    # `(if (whoopsReady) <four buttons> else <the game's own>)`, or, where the game's dialog cannot
    # carry four buttons (the subtitled KQ5), `(if (and (whoopsReady) (== <first box> n)) ...`
    boxes = sum(len(re.findall(r"\(if \((?:and \()?whoopsReady\)", t)) for t in src.values())
    cases = sum(len(re.findall(r"\(\d+\s*\(whoopsBack\)\s*\)", t)) for t in src.values())
    # a button label is the word alone, give or take pad characters -- not the save-name strings
    labels = sum(len(re.findall(r"\{[^{}A-Za-z\s]*Whoops![^{}A-Za-z\s]*\}", t)) for t in src.values())
    want_boxes, want_hooks = EXPECT[game]
    check("%s: %d death box(es), each with the button and its case" % (game, want_boxes),
          boxes == cases == labels == want_boxes, "boxes %d, cases %d, labels %d" % (boxes, cases, labels))
    user = P._class_owner_title(dest, "User")
    hooks = src.get(user, "").count("(whoopsMark)")
    check("%s: %d command hook(s) in the User class" % (game, want_hooks), hooks == want_hooks, "found %d" % hooks)
    main = src.get("Main", "")
    check("%s: the main script exports the three entry points" % game,
          all(re.search(r"^\t%s \d+$" % p, main, re.M) for p in W.PUBLIC))
    r = P.compile_project(dest)
    bad = [t for t, _ in r["failures"] if t in touched]
    check("%s: every edited script compiles" % game, not bad, ", ".join(bad))
    if bad:
        return
    written = P.emit_patches(dest, touched, nums, out_dir)
    check("%s: every edited script is emitted" % game, all(w["ok"] for w in written) and len(written) == len(touched),
          ", ".join(w["title"] for w in written if not w["ok"]))
    pairs = [p for w in written if w["ok"] and len(w["paths"]) == 2 for p in w["paths"]]
    if pairs:
        p = subprocess.run([sys.executable, os.path.join(_ROOT, "tools", "verify_sci_script.py")] + pairs,
                           capture_output=True, text=True)
        check("%s: the loader accepts all %d script/heap pairs" % (game, len(pairs) // 2), p.returncode == 0,
              (p.stdout + p.stderr).strip().splitlines()[-1] if (p.stdout + p.stderr).strip() else "")


def run(games):
    for g in games:
        run_game(g)
    print("\n%s" % ("ALL PASS" if not FAILED else "%d FAILED" % len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:] or list(EXPECT)))
