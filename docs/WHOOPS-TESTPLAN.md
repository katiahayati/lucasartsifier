# Trying Whoops! by hand

Ten minutes a game. The rig already checked the mechanics in all six (see "As built" in
`docs/WHOOPS-DESIGN.md`); what it cannot tell is how it *feels*: whether the place you are put
back is the place you expected, and whether anything hitches while you play.

## Where the test copies are

Separate folders, so nothing you have been playing is touched:

| Game | Folder | ScummVM |
|---|---|---|
| Leisure Suit Larry 2 | `~/sierra/patched/whoops/lsl2` | Add Game, pick the folder |
| King's Quest IV | `~/sierra/patched/whoops/kq4` | |
| King's Quest V (with subtitles) | `~/sierra/patched/whoops/kq5` | |
| King's Quest V (as the store ships it) | `~/sierra/patched/whoops/kq5-store` | |
| King's Quest VI | `~/sierra/patched/whoops/kq6` | |
| Laura Bow 2 | `~/sierra/patched/whoops/lb2` | |
| Gabriel Knight | `~/sierra/patched/whoops/gk1` | |

From Windows: `\\wsl.localhost\Ubuntu_latest\home\hayati\sierra\patched\whoops\<game>`.

Each is the full patch on a fresh copy of the game: the guards and picker exactly as `main`
builds them today, plus Whoops!. **Start a new game.** Your existing saves will not load there,
and saves made there will not load in your other copies: the main script is a different size.

For LSL2, KQ4 and LB2, "as `main` builds them today" is not the build you played. That has
nothing to do with Whoops!: LB2's two act-one guard scripts (210, 280) are no longer emitted,
KQ4 has three more guard scripts (16, 18, 305), and LSL2 differs by a few bytes in five files.

## What to try

| # | Do | You should see | |
|---|---|---|---|
| 1 | Walk somewhere, then do something fatal with one command | The usual death, then the box with **Whoops!** as its first button | ☐ |
| 2 | Press Enter, or click Whoops! | You are standing where you were just before that command. Score and inventory as they were | ☐ |
| 3 | Walk off something (a cliff, into water) | Whoops! puts you back just before the click or key that sent you there | ☐ |
| 4 | Die, press Whoops!, do nothing, let the same thing kill you again, press Whoops! | The same spot again. One step back is all there is | ☐ |
| 5 | Open the game's Restore list | One row named `Whoops! (…)`, at the top. Never more than one, however long you play | ☐ |
| 6 | Save by hand. Play on a few commands. Restore that save, and die *without* giving a command | The box has no Whoops! button: the recording belongs to the future you left | ☐ |
| 7 | Same as 6, but give one command before dying | Whoops! is back | ☐ |
| 8 | Set the guards to Off in the picker, then die | Whoops! is still there | ☐ |
| 9 | Just play for a while, with the keyboard as well as the mouse | No stutter when you click, type or hold an arrow key | ☐ |

Row 9 is the one nobody has checked at all.

## A quick death in each game

Open ScummVM's debugger (Ctrl+Alt+D), type the commands, then `go` to return to the game.

| Game | Debugger | Then, in the game | Checked on the rig |
|---|---|---|---|
| LSL2 | `room 38` | Type `jump ship` (lifeboat deck) | yes |
| KQ4 | `room 11` | Click the ground at the far right. Rosella starts hidden behind the middle tree; a tree grabs her as she passes | yes |
| KQ5 | `room 2` | Let Cedric finish his warning, then walk-click on the snake, upper right | the death yes; the clean rerun clicked while Cedric was talking and nothing happened |
| KQ6 | `room 460` | Click the Hand on the spider web, bottom left | no: read from the script only |
| LB2 | walk somewhere, then `vv g 145 1` and `room 99` | Nothing: that is the death screen | yes (forced) |
| GK1 | walk somewhere, then `room 770` | Nothing: that is the death screen | yes (forced) |

LB2 and GK1 are forced because no death in either is one teleport and one action away. With a
forced death Whoops! puts you back just before the walk you did before opening the debugger.

Two unforced ones read from the scripts and never run: LB2 `room 650`, Hand on the mousetrap;
GK1 `vv g 123 5` then `room 260`, where the museum snake drops on Gabriel and kills him within
seconds unless you do the right thing.

## Things to look at and tell me

- **GK1's button.** The game's three are painted stone; ours is a plain white-framed text
  button above RESTORE. It works. Whether it is acceptable is yours to say.
- **KQ6's box.** The row is four buttons wide now, so the icon above it sits left of centre.
- **KQ4's box.** Four buttons only fit with the padding taken off the game's own three, so
  Restore, Restart and Quit are narrower than stock.
- **KQ5's box is two boxes.** The subtitle patch's dialog cannot take a fourth button, so a
  death first shows the usual text with **Whoops!** and **Other**; Other brings up the usual
  Restore / Restart / Quit. The store game (no subtitles) gets all four in one box.
- **Where you land.** After a death you did not cause with your last command (a timer, a
  chase), Whoops! may put you somewhere already hopeless. That is the design; say if it
  bothers you in practice.

## Known limits

- A command given inside the inventory window is not a recording point. Whoops! then goes back
  to the last command before you opened it.
- With twenty or more saves already in the folder when the patch first runs, nothing is
  recorded until one goes.
- Not tried under DOSBox.

## If something looks wrong

Tell me the game, the row, and what you did last. The folder is enough for me to look.
