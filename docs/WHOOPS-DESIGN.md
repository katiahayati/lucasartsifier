# Whoops! — a fourth button on the death screen

Branch `whoops`, off `main`. Designed 2026-12-02; built the same night (`src/whoops.py`).
USER decisions: one step back only ("i only want rung 1"); it stays on in every guard mode,
Off included ("guards off should still have it"); make it work under ScummVM and the original
interpreter both if possible, without that being a gate.

Sections 1 to 4 are the design. "As built" near the end says where the build differs and what
the rig showed.

## What the player gets

Graham steps off the mountain path. The box that has always said **Restore / Restart / Quit**
now starts with **Whoops!**. Press it and Graham is back on the path, standing where he stood
just before you clicked: score, inventory, music, everything as it was. You never made a save.

That is the whole feature: one button, one step back.

## What "right before the thing that killed you" means

**Just before the last command the game accepted from you**: a typed line, a click with a
verb, a click to walk, an arrow key.

Why that is the right place for nearly every death:

- Of 270 death sites in the six games, 259 sit at the end of a scene script: something starts
  the scene, the animation plays with the controls locked, then the box appears. (An
  approximate text census of the decompiled scripts; the other 11 are LSL2 command handlers and
  per-tick checks, one KQ4 room entry and one KQ6 helper.)
- While the controls are locked the game accepts nothing, so nothing is recorded. The
  recording is therefore always from before the scene began.
- What starts a death scene is a command (drink it, open it, talk to him) or a per-tick check
  in the room (you walked onto the wrong spot). The second kind is about 40% of KQ4's death
  scenes and half of KQ5's, by the same rough count, which is why walk clicks and arrow keys
  must count as commands.

## How it works

**The recording is an ordinary saved game**, made silently by the game's own save call into one
slot the feature keeps for itself. Nothing else in SCI can put a whole game state back; a
hand-written "undo the death" per scene would be 270 pieces of declared knowledge.

**When it is made.** In the one place each game dispatches the player's commands (the `User`
class), at the moment a command has been accepted and before anything acts on it. Each
recording replaces the one before.

**Going back** is the game's own restore path with the slot chosen by the feature instead of
by the Restore dialog. The engine then does what it does after any restore: throws away
whatever was running, redraws, and resumes the main loop. The command that was about to be
carried out is simply gone. Sierra's own Save is also called from inside an event handler, and
each game's after-restore code already cleans up the event in flight, so this is a path the
engines were built for.

**Never offering a stale recording.** Restore an old save by hand and the slot still holds a
recording from the future you abandoned. So each recording gets a short stamp, written both
into the game state and into that save's name. At the death box the feature lists the saves
and compares the slot's name with the stamp the current game state expects. If they differ,
the box is the stock three buttons. The first command you give makes the slot current again.

**Where the code lives.** One new global (the stamp; GK1 needs a second, for a string object),
allocated the way the guard mode already is. Logic in the main script, which every shipped
patch already replaces. One call at each command hook in `User`, one button at each death box.

## What was checked, and where

Engine (ScummVM source, `tools/scummvm-ref/engines/sci/engine`):

| Fact | Where |
|---|---|
| A script can save with no dialog; the call is refused only from inside a kernel call | `kfile.cpp:1092`, `:1116` |
| SCI0–SCI1.1: a slot number of 100 or more overwrites that existing slot and fails if it is missing; a lower number creates the first free slot | `kfile.cpp:1134`–`1205` |
| So the feature must create its slot once, find it by name, and remember its number | follows from the above |
| A script restore needs the 100-or-more number | `kfile.cpp:1265` |
| GK1 (SCI2): the script's slot number maps straight to a slot, with no must-exist rule | `kfile.cpp:1388`–`1435`, `file.cpp:458` |
| After a restore the engine restarts the game at its `replay` method | `sci.cpp:699`–`704` |
| Slots 0 and 999 are hidden from save lists; the list a game sees is the 20 newest | `file.cpp:299`, `:362`–`368`, `file.h:39` |
| A save file is small: 34 KB for the one KQ6 save on this machine | measured |

Games (decompiled scripts):

| Game | Death box | Buttons are | Command dispatch |
|---|---|---|---|
| LSL2 | `dyingScript` in the main script | text, one dialog call | `User doit`: walk click, arrow key, parsed line |
| KQ4 | the game object's `doit` | text, one dialog call | same three points |
| KQ5 | `proc0_26` in the main script | text, one dialog call | `User handleEvent`: one "command and input allowed" gate, plus arrow-key walking |
| KQ6 | room 640, plus three inline boxes (scripts 84, 690, 820) | text, placed by pixel | same gate |
| LB2 | room 99 | text from the message file | same gate |
| GK1 | room 770 | three painted bitmaps | same gate (script 64996) |

- Every game's after-restore code disposes the event in flight and any open box before
  redrawing (`Game replay`, read for LSL2, KQ5, KQ6).
- The pipeline has already shipped recompiled scripts that define classes, in all six games,
  so recompiling `User` is not a new kind of edit.
- GK1's third button is Restart, not a retry: it goes to room 93, `restartGame`.

## What it adds to each patch

| Game | New files | Existing files touched |
|---|---|---|
| LSL2, KQ4, KQ5 | `User` (996) | main script |
| KQ6 | `User`, scripts 84, 690, 820 | main script, 640 |
| LB2 | `User`, 99 | main script |
| GK1 | `User` (64996), 770 | main script |

## What the player will notice besides the button

- **One extra row in the Restore list**, named "Whoops!" with a stamp, always the newest.
  There is no hidden slot a script can reach in SCI0–SCI1.1. A game's own list shows 20 saves,
  so with 20 or more of your own the oldest falls off it; ScummVM's own list shows everything.
- **A save on every command.** Expected to be imperceptible; not measured.
- Nothing else. A recording changes no game state apart from the feature's own stamp.

## What it does not do

- **It goes back one command, no further.** If your last command was already too late (the
  ogre was a step behind you when you clicked), Whoops! puts you back in the same spot every
  time. From there it is an ordinary Restore.
- **It does not rescue a dead end.** If the cause is an hour old (LSL2's spinach dip, carried
  past the last place you could get rid of it), the step back is already doomed. That is what
  the guards are for; the two are complementary.
- **It offers nothing right after a hand restore** until you give a command.
- **It is not a new way to reach any state.** The recording is a state you were in.

## As built

**The slot is never remembered; it is looked up every time.** The first design kept the slot's
number in a global. That is unsafe: delete the Whoops! save in ScummVM, make a save of your own
in the freed slot, and the remembered number now points at *your* save. So every recording
does what each game's own Save dialog does (`SRDialog doit`, read in all six):

1. list the saved games;
2. if one is named `Whoops! ...`, overwrite that one;
3. otherwise take the smallest number no listed save has;
4. if the list is already full (twenty), record nothing.

This is also the one protocol that means the same thing to both interpreters. ScummVM reads a
listed number as "overwrite this slot" and an unlisted low one as "make a new slot"; Sierra's
interpreter reads both as "this slot". Sierra's own dialog relies on exactly that.

**The button is offered only on an exact name match.** The box lists the saves and looks for
one named `Whoops! (<stamp>)` with the stamp the present game state holds.

**No recording while a death is on screen**, or the recording would be of the death. Read off
each game: a room that exists only to show the box (KQ6 640, LB2 99, GK1 770), the "you are
dead" global where a game has one and it leads to the box (LSL2, KQ4), a death script running
out of the main script (LSL2). GK1 needs this: its death room hands control back so that a
click can skip the narration, and on the rig that click recorded nothing.

**The row of buttons is measured with the game's own font.** In LSL2, KQ4 and KQ5 a button is
as wide as its text, rounded up to sixteen pixels (`DButton setSize`). "Whoops!" is narrower
than "Restore", so it takes one pad character more; and KQ4's three buttons already fill the
screen, so there every label gives up padding until four fit. KQ6 and LB2 place buttons by
pixel: ours takes the first place and the others move along by their own pitch. GK1's are
painted; ours is a text button above the first.

**Two steps where four buttons cannot be passed.** The KQ5 this project plays carries a fan
subtitle patch, and that patch replaces the game's dialog procedure with one that copies its
arguments into a twenty-word array. The game's own death box passes 19; with a fourth button
it passes 21 and comes up as its text alone. The limit is read off the dialog procedure, and
where the four-button call would exceed it the death shows a first box instead: the game's own
dialog with its buttons replaced by **Whoops!** and **Other**, where Other goes on to the
game's usual box. The store KQ5 has no such limit and gets the ordinary four-button box.

**What the rig showed** (ScummVM 2026.3.1git with the project's scripted-input patches;
scratch copies; first with Whoops! alone, then again with the full patch: guards, picker and
Whoops! together):

| Game | Recorded on | Death used | Result |
|---|---|---|---|
| LSL2 | walk click, typed line | status global, as a death site sets it | back to the state before the last command |
| KQ4 | walk click, typed line | death global | same |
| KQ5 (store game) | walk clicks | the snake's own death scene, room 2 | same; back in room 1 |
| KQ5 (subtitled) | walk clicks | the same scene | same, from the first box; Other shows the game's own three |
| KQ6 | walk clicks | the game's death procedure, replayed step by step | same; death flag cleared |
| LB2 | walk clicks | death room 99 | same |
| GK1 | verb clicks | death room 770 | same; screen rebuilt correctly |

"Same" means room, ego position and stamp equal what was read before the last command.
In every game one save file held every recording; Return on the box presses Whoops!.

- Stale recording (LSL2): save by hand, record again, restore the hand save, die. The box was
  the stock three buttons.
- Cost (LSL2): 20 walk clicks took 0.08 s longer than 20 mouse moves, with 31 saves in the
  folder. About 4 ms a recording. On GK1 and KQ6 one engine save was too quick to time through
  the debugger (under its 20 ms tick); their save files are 41 KB and 31 KB.

**What it changes in the emitted patches** (bytes, each Whoops! build against `main`'s own
build of the same game): every guard file is identical. The main script grows by 424 to 870
bytes; KQ6's death room script by 130; and each patch gains the `User` script and its
death-box scripts (LB2 99; GK1 770; KQ6 84, 690, 820).

**The frozen emission check.** `tools/measure_emitted_bytes.py` has its own copy of the build
order, and it is the one the emission manifest hashes; until the pass was added there the
check reported nothing to bless. With it in, the check is red on this branch until the user
blesses the new emission (`tools/bless_emission.py --write`).

**Not covered by a hook.** A command given inside a modal window that runs its own event loop
(the inventory window in the point-and-click games) does not pass through `User`, so it is
not a recording point. Whoops! then goes back to the last command before that window opened.

## Assumptions not yet tested

1. A save per command causes no hitch a person notices. Measured only on LSL2, and only as
   wall-clock time on the rig; nobody has played with it. Sound was off on the rig.
2. Your ScummVM behaves as the rig's does. The slot rules it relies on have not changed in
   years, but the rig runs a development build.
3. **The original interpreter under DOSBox is untested**, here or anywhere. The save protocol
   is Sierra's own dialog's, so it should mean the same there. Two things could differ: the
   stack (the list buffers are sized as Sierra's own, and sit one call deeper), and GK1, whose
   own scripts keep the save catalog, so a recording may never be listed there and the button
   would then simply never appear.
4. A player who already has twenty or more saves when the patch first runs gets no recording,
   silently, until one of them goes.

## Alternatives considered

- **Further steps back** (entry to this room, entry to the room before, reached by dying again
  without acting). In the first draft; dropped at the USER's direction. It cost two more rows
  in the Restore list and a rule the player had to discover.
- **Re-enter the room and reposition.** Cheap, but nothing the death scene changed is undone:
  flags set, items spent, the clock. Unsound.
- **A recording every few seconds.** Needs no `User` edit, but it lands *after* the fatal
  click as often as before it.
- **Room entry only.** It throws away everything you did in the room.

## Checks, when built

Functional, on the rig, per game: a death from a command and one from walking each return to
the state recorded before the command (room, position, score, inventory, flags); a hand
restore of an older save followed by a death offers no stale recording; the save folder holds
one Whoops save, not more, after many commands; guard mode Off (see below). The emission
manifest gains the new files, which is a bless.

## Decisions

1. **Guard mode Off.** USER: Whoops! stays on in every mode.
2. **DOSBox.** USER: not a concern right now; make it work on both if possible. See "As built".
3. **GK1's button.** Not answered; built as a plain text button. It looks out of place beside
   the painted three and is the first thing to look at.
4. **Where the button sits.** Not answered; built first, so Enter presses it.
