"""Regression: KQ5 as the store ships it must analyze exactly like the KQ5 this project played.

The KQ5 folder this project analyzed, patched and play-tested carries a fan subtitle patch, and
that patch replaces the game's main script with one built by another compiler. Two defects hid
behind each other there (docs/KQ5-MAIN-SCRIPT.md):

  1. that main script addresses the game's globals as its own locals, which the tool did not
     recognize -- so script 0 was never read at all (`ir._main_locals_are_globals`);
  2. once script 0 IS read, the "say a line" procedure's speaking flag is a state write at every
     call site, and a write under `has: X` was taken as X being USED there -- the Wand "needed"
     in 66 rooms, and a guard refusing Cassima her locket (`vocab.bookkeeping_writes`).

The played result was right, by the accident of (1) hiding (2). This pins it on purpose: both
versions of the game are run through the whole analysis and must agree on every finding and
every guard, and the store game must not carry the false ones.

Needs the store game decompiled (build/sweep/kq5plain) and its folder
(build/share/stock/Kings Quest 5); skipped, by name, when they are not on this machine.
"""
import collections
import dataclasses
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_ROOT, "src"))

import config                                                            # noqa: E402
import ir as I                                                           # noqa: E402
import snapshot                                                          # noqa: E402
import vocab                                                             # noqa: E402

PASS, FAIL = [], []


def check(name, ok, detail=""):
    (PASS if ok else FAIL).append(name)
    print("  [%s] %s" % ("PASS" if ok else "FAIL", name))
    if not ok and detail:
        print("      " + detail)


def run():
    subtitled = config.by_name("kq5")
    swept = config.sweep_config("kq5plain")
    folder = os.path.join(_ROOT, "build", "share", "stock", "Kings Quest 5")
    if subtitled is None or swept is None or not os.path.isdir(folder):
        print("  (skip kq5 store game -- needs build/sweep/kq5, build/sweep/kq5plain and "
              "build/share/stock/Kings Quest 5; see docs/KQ5-MAIN-SCRIPT.md)")
        return True
    store = dataclasses.replace(swept, resource_dir=folder)

    for label, cfg in (("subtitled", subtitled), ("store", store)):
        ir = I.load_ir(cfg.ir_path)
        main = ir.scripts[0]
        bodies = list(main.procs.values()) + [b for o in main.objects for b in o.methods.values()]
        kinds = collections.Counter(n["vtype"] for body in bodies for n in I.walk(body)
                                    if n.get("t") == "Variable")
        check("%s game: the main script's own variables are read as the game's globals" % label,
              kinds.get("Local", 0) == 0 and kinds.get("Global", 0) > 100, str(dict(kinds)))
        kept = vocab.bookkeeping_writes(ir)
        check("%s game: the speech and hands-off procedures are recognised by what they do"
              % label, {g for g, _v in kept.get(0, ())} == {102, 401},
              "found %s" % {k: sorted(v, key=str) for k, v in kept.items()})

    a = snapshot.snapshot(subtitled, with_placements=True)
    b = snapshot.snapshot(store, with_placements=True)
    diff = [k for k in sorted(a) if a[k] != b[k]]
    check("the store game and the subtitled game give the same findings and the same guards",
          not diff, "they differ in: %s" % ", ".join(diff))
    for item in ("Wand", "Mordack_s_Wand", "Key", "Sled"):
        check("store game: %s is not a softlock item -- a spoken line is not a use" % item,
              item not in b["softlock_items"])
    check("store game: nothing guards giving Cassima the locket (rm57->rm683)",
          not any(r.startswith("rm57->rm683") for r in b["edge_specs"]),
          str([r for r in b["edge_specs"] if r.startswith("rm57->rm683")]))
    check("store game: every guard that was played is still placed",
          sum("applied=True" in r for r in b["placements"]) == 31,
          "%d placed" % sum("applied=True" in r for r in b["placements"]))
    return not FAIL


if __name__ == "__main__":
    ok = run()
    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    sys.exit(0 if ok else 1)
