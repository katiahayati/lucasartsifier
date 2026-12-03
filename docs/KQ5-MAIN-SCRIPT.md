# KQ5: the main script the tool could not read, and what it was hiding

Found 2026-12-02 while building a KQ5 patch for the game as the store ships it.

## What was wrong

**1. The KQ5 we analyzed was never the store's game.** The folder this project analyzed, patched
and play-tested has a fan subtitle patch installed (mcmagi's KQ5 CD Text Patch 1.0.1). That patch
replaces the game's main script with one built by a different compiler.

**2. The tool could not read that main script.** In SCI the main script's local variables *are*
the game's globals. Sierra's compiler addresses them with the global instructions; the patch's
compiler uses the local ones. Same storage, same meaning. The tool only recognized the first.

| game | main-script references to globals, as `Global` | as `Local` |
|---|---|---|
| LSL2 | 165 | 0 |
| KQ4 | 249 | 0 |
| KQ6 | 187 | 0 |
| LB2 | 261 | 0 |
| GK1 | 138 | 0 |
| KQ5, store game | 189 | 0 |
| **KQ5, subtitled (the one we used)** | **0** | **190** |

So every KQ5 result this project had was derived with the main script dark: not the ego, not a
flag, not one write in it was seen.

**3. With the main script readable, the tool mistakes talking for using.** KQ5's "say a line"
procedure (`proc0_29`) sets and clears a speaking flag (global 401) around the engine's audio
call; its hands-off procedure (`proc0_2`) sets global 102. A write made by a procedure is
recorded at every place the procedure is called, and a write that only happens when you hold X
was taken as evidence that X is used in that room. On the store game 3,374 of 5,281 recorded
writes are the speaking flag. The results:

- four false softlock items: the Wand (which USER had already ruled false in August), Mordack's
  Wand, the Key, the Sled;
- a new guard refusing to give Cassima the locket until you hold both wands — blocking the one
  action that protects you;
- a stricter sled-ride guard.

The played result was right, by accident: defect 2 hid defect 3.

## What changed

- **`ir._main_locals_are_globals`** — a reference to one of script 0's locals is a reference to
  a global, however it was compiled. A no-op on a Sierra-built main script.
- **`vocab.bookkeeping_writes`**, read through **`missability.use_writes`** — stipulated about
  the engine, not about a title (USER, 2026-12-02): *saying a line and switching player control
  are not an item being used.* A procedure whose body makes the engine's audio call (`DoAudio`) or
  writes the engine's `User` control switch is a speech or control procedure, and the exact
  assignments it makes are its own bookkeeping, not evidence of use. A death procedure is
  excluded even though it plays the death music: a call to it is already a death.

  It is applied at every place that asks "does this clause do anything": where an item is
  required (`build_maps`), where holding it arms something (`real_uses`), whether a consumption
  accomplishes nothing (`pure_sinks`, `_armed_wrote`) and what an item does in a set of rooms
  (`_uses_in`). Shutting only the first left the Pie "still needed" at the bake shop, where the
  baker merely remarks on it. The writes themselves stay in the model as register changes:
  LSL2's hands-on procedure puts the game's status back to normal, and that is real.

  It is derived from the game's code AS LOADED (`missability._build` keeps it on
  `ir.bookkeeping`), before any lowering rewrites the sends it looks for. Derived later, as it
  first was, it missed KQ5's battle hands-on -- found by an independent review of `ec07b9a`.

  What it finds: KQ5 `proc0_29` (g401), `proc0_2`/`proc0_3` (g102) and the battle's own hands-on;
  LSL2 `proc0_2` (g101 := 0); KQ4 `proc0_8`/`proc0_9` (g114, g189, g204); nothing in KQ6, LB2
  or GK1, whose speech and control go through methods that write no global.

## What the rule does not cover (decided, USER 2026-12-02)

- **Text.** A line DRAWN with the engine's display call is not covered, only one that is
  spoken. KQ5's caption procedure `proc0_15` clears global 156 and six of its writes still
  count as evidence, two under "holding the Tambourine" in room 2 -- where the Tambourine
  really is used. On a text-only game the defect described here would come back.
- **The hands-off half is kept.** Its only measured effect is on the sled-ride guard
  (`rm32->rm33`), which without it would also demand one of fish / shoe / stick / leg of lamb
  and one of shoe / stick / leg of lamb; nobody has judged those two clauses against the game.
  (Measured in the `sq5`-checkout simulation, not again on this branch.)
  It also means the Key's use on the inn's kitchen door (room 27) is not on record, as before.

## A rule that was tried and thrown away

"A register that nothing reads cannot matter, so writing it is not evidence." Measured on all
six games before building: it drops real uses (KQ4's Gold Key at rooms 81 and 82 writes
registers nobody reads; KQ6's royal ring at 260; GK1's voodoo code at 240) and does not even
catch the speaking flag, which its own procedure reads before changing the volume.

## Evidence

- Re-labelling the 190 references in a copy of the subtitled game's input, with no code change,
  made its analysis identical to the store game's on all 24 snapshot keys.
- Leaving the two flags out of the evidence, again with no code change, made the store game's
  analysis the played result.
- With the code changed: the subtitled and store games give identical snapshots; against the
  frozen KQ5 result the only differences are the synthetic death register moving from 401 to
  402 (401 is a real global; the old number was a collision the dark main script hid) and
  every later synthetic register moving by one. 19 softlock items, 31 guards placed,
  placements identical.
- The two "no code change" simulations above were run on the main checkout, which was on the
  `sq5` branch, not on `main`, and patched `build_maps` alone. They chose the design; the
  evidence that it is right is the gate on this branch.
- LSL2 and KQ4: full before/after snapshots identical. KQ6, LB2, GK1: the rule removes nothing.

`src/test_kq5_store_game.py` pins it: both versions of KQ5 through the whole analysis, equal on
every finding and guard, and the store game free of the four false items and the locket guard.

## The store game on this machine

`build/share/stock/Kings Quest 5` is the analyzed folder minus the 19 files the subtitle patch's
own manifest lists, with the original script 0 it saved put back. It matches the store's own
hash list (`goggame-1207661163.hashdb`) on all 51 game files. Decompiled into
`build/sweep/kq5plain`:

    dotnet vendor/sci-tools/Snuffer/bin/Release/net8.0/Snuffer.dll -d --json \
        "build/share/stock/Kings Quest 5" build/sweep/kq5plain

## The other games' folders

Checked the same day against each store install's own hash list (`goggame-*.hashdb`: a zip
holding 1,056-byte records, a name padded to 1,024 bytes and an MD5 in hex):

| folder | files the store lists | match | loose scripts the store does not list |
|---|---|---|---|
| KQ6 | 113 | 113 | none |
| LB2 | 127 | 127 | none |
| GK1 | 523 | 523 | none |
| SQ5 | 121 | 121 | none |
| KQ4 | 21 | 21 | none |
| KQ5, as analyzed | 55 | 54 (script 0 differs) | the subtitle patch's |
| LSL2 | no hash list in the folder | — | not checkable this way |

So KQ5 was the only one. LSL2's folder is not a store install and cannot be checked against one.
