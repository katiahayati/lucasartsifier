# Whoops! — a fourth button on the death screen

Design only; nothing is built. Branch `whoops`, off `main`. Written 2026-12-02.

## What the player gets

Graham steps off the mountain path. The box that has always said **Restore / Restart / Quit**
now starts with **Whoops!**. Press it and Graham is back on the path, standing where he stood
just before you clicked: score, inventory, music, everything as it was. You never made a save.

If that spot is already hopeless (the ogre was a step behind you when you clicked), do nothing,
die again, and Whoops! takes you one rung further back: to the moment you walked into that room.
Once more, and you are at the door of the room before it.

That is the whole feature: one button, three rungs.

## What "right before the thing that killed you" means

| Rung | Where it puts you |
|---|---|
| 1 | Just before the last command the game accepted from you: a typed line, a click with a verb, a click to walk, an arrow key |
| 2 | The first moment you had control after entering the current room |
| 3 | The same, for the room before |

**Whoops! goes to rung 1.** It goes one rung further each time you die *without having given a
command since you were put back*.

Why "the last command the game accepted" is the right place for nearly every death:

- Of 270 death sites in the six games, 259 sit at the end of a scene script: something starts
  the scene, the animation plays with the controls locked, then the box appears. (An
  approximate text census of the decompiled scripts; the other 11 are LSL2 command handlers and
  per-tick checks, one KQ4 room entry and one KQ6 helper.)
- While the controls are locked the game accepts nothing, so nothing is recorded. The newest
  recording is therefore always from before the scene began.
- What starts a death scene is a command (drink it, open it, talk to him) or a per-tick check
  in the room (you walked onto the wrong spot). The second kind is about 40% of KQ4's death
  scenes and half of KQ5's, by the same rough count, which is why walk clicks and arrow keys
  must count as commands.

Where the last command is *not* the cause — a timer that ran out, a chase that was lost three
clicks ago — rungs 2 and 3 are the answer, and beyond them an ordinary save.

## How it works

**A recording is an ordinary saved game**, made silently by the game's own save call into one
of three slots the feature keeps for itself. Nothing else in SCI can put a whole game state
back; a hand-written "undo the death" per scene would be 270 pieces of declared knowledge.

**When a recording is made.** In the one place each game dispatches the player's commands (the
`User` class), at the moment a command has been accepted and before anything acts on it:

- rung 1: before every accepted command;
- rungs 2 and 3: on the first tick with control after the room number changes, alternating
  between two slots so the older one is always "the room before".

**Going back** is the game's own restore path with the slot chosen by the feature instead of
by the Restore dialog. The engine then does what it does after any restore: throws away
whatever was running, redraws, and resumes the main loop. The command that was about to be
carried out is simply gone. Sierra's own Save is also called from inside an event handler, and
each game's after-restore code already cleans up the event in flight, so this is a path the
engines were built for.

**Knowing which rung you are on.** Three facts are written into the game state just before each
recording, so every recording carries its own copy:

- which slot this recording is;
- "no command since" — cleared before saving, set right after. After a restore it therefore
  reads clear until you act, which is how "died again without acting" is recognized;
- a short stamp for each slot, which is also written into that save's name.

**Never offering a stale rung.** Restore an old save by hand and the three slots still hold
recordings from the future you abandoned. At the death box the feature lists the saves and
compares each slot's name with the stamp the current game state expects. A slot that does not
match is skipped. If no rung is left, the box is the stock three buttons.

**Where the code lives.** State in new globals, allocated the way the guard mode already is.
Logic in the main script, which every shipped patch already replaces. One call at each hook in
`User`, one button at each death box.

## What was checked, and where

Engine (ScummVM source, `tools/scummvm-ref/engines/sci/engine`):

| Fact | Where |
|---|---|
| A script can save with no dialog; the call is refused only from inside a kernel call | `kfile.cpp:1092`, `:1116` |
| SCI0–SCI1.1: a slot number of 100 or more overwrites that existing slot and fails if it is missing; a lower number creates the first free slot | `kfile.cpp:1134`–`1205` |
| So the feature must create its slots once, find them by name, and remember their numbers | follows from the above |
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

- **Three extra rows in the Restore list**, named "Whoops!" with a stamp, always the newest.
  There is no hidden slot a script can reach in SCI0–SCI1.1. A game's own list shows 20 saves,
  so with more than 17 of your own the oldest fall off it; ScummVM's own list shows everything.
- **A save on every command.** Expected to be imperceptible; not measured.
- Nothing else. A recording changes no game state apart from the feature's own globals.

## What it does not do

- **It does not rescue a dead end.** If the cause is an hour old (LSL2's spinach dip, carried
  past the last place you could get rid of it), every rung is already doomed. That is what the
  guards are for; the two are complementary.
- **It does not go back further than the previous room.**
- **It offers nothing right after a hand restore** until you give a command or change rooms.
- **It is not a new way to reach any state.** Every rung is a state you were in.

## Assumptions not yet tested

1. A save per command causes no visible hitch, cursor flicker or sound hiccup, including with
   a full save folder. GK1 is the one to measure.
2. The create / find-by-name / overwrite protocol behaves as the source reads, on the ScummVM
   the rig runs and on yours.
3. Restoring from inside each death scene works. It should: Sierra's own Restore button sits
   in the same box.
4. A recompiled `User` loads and behaves identically in all six.
5. **The original interpreter under DOSBox.** There a low slot number is not "make a new slot"
   but "write this slot", so the same script could overwrite a player's own save. The design
   answer is that the feature switches itself off when the engine does not list the slot it
   just created. By then it has written one file, to slot 99, which I believe Sierra's dialog
   never hands out. All of this rests on how Sierra's interpreter keeps its save directory,
   which I have not read.

## Alternatives considered

- **Re-enter the room and reposition.** Cheap, but nothing the death scene changed is undone:
  flags set, items spent, the clock. Unsound.
- **A recording every few seconds.** Needs no `User` edit, but it lands *after* the fatal
  click as often as before it.
- **Room entry only.** One rung, simplest, and what rung 2 already is. It throws away
  everything you did in the room.
- **A longer history of commands.** With keyboard walking the last three commands are the
  last three taps, a second of game time. Rooms are the useful coarse step.

## Checks, when built

Functional, on the rig, per game: a death from a command and one from walking each return to
the state recorded before the command (room, position, score, inventory, flags); dying again
without acting reaches rung 2; a hand restore of an older save followed by a death offers no
stale rung; the save folder holds three Whoops saves, not more, after many commands; guard mode
Off (see below). The emission manifest gains the new files, which is a bless.

## Decisions I need from you

1. **Guard mode Off.** I would make Off mean a stock game: no recordings, no button. The
   alternative is a separate switch, since someone may want Whoops! without the guards.
2. **DOSBox.** I would ship this as ScummVM-only and self-disabling elsewhere, per assumption 5.
3. **GK1's button.** The other three are painted. A fourth would be a plain text button unless
   you want art made.
4. **Where the button sits.** I would put Whoops! first, so Enter presses it.
