"""Whoops!: a button on the death box that puts the player back just before the last command
the game accepted from them.  Design: docs/WHOOPS-DESIGN.md.

Nothing here names a game. Every piece is read off the game's own code:

  * THE DEATH BOX is a `switch` over a dialog, in a place the analyzer already reads as death
    (`vocab.derive_death*`), one of whose cases is the game's own `restore:` and another of
    which sets the quit global. The button is added to that dialog and a case to that switch.
  * A COMMAND is what the game's `User` class hands on once it has decided the player may act:
    the "user event, and input is allowed" gate of the point-and-click games, and every place the
    class passes an event to the alter ego or to `said:`. The recording is made there, BEFORE
    anything acts on the command.
  * THE RECORDING is an ordinary save made with the game's own `SaveGame` statement (copied from
    its `Game save`), and going back is its own `RestoreGame` with everything its `Game restore`
    does first. Which slot to write is decided the way the game's own Save dialog decides it:
    list the saves, overwrite the one with our name, otherwise take a number nobody has. That
    is the one protocol that means the same thing to ScummVM and to Sierra's interpreter.
  * STALE RECORDINGS: each one carries a stamp in the game state and in its name. The button is
    offered only when a listed save has exactly the name the present state expects.

The feature is independent of the guard mode: it is there in Full, Lite and Off.
"""
from __future__ import annotations

import os
import re

import extract as X
import patcher as P
import vocab
from sexpr import code_finditer, depth1_else, skip_noncode

LABEL = "Whoops!"
PREFIX = "Whoops! "                 # the first eight characters of every recording's name
NAME_FORMAT = "Whoops! (%x)"
PROCS = ("whoopsMark", "whoopsReady", "whoopsBack", "whoopsSlot")
PUBLIC = PROCS[:3]                  # what other scripts call
_WS = " \t\r\n"
assert len(PREFIX) == 8


class Refuse(Exception):
    """A derivation this module needs did not come out; the game gets no Whoops and says why."""


# --------------------------------------------------------------------------------------------
# reading source text
# --------------------------------------------------------------------------------------------

def _end(text, i):
    """Offset just past the element starting at `text[i]`: a form, a `[...]`, a string, a token."""
    n, c = len(text), text[i]
    if c in "([":
        close = ")" if c == "(" else "]"
        depth, j = 0, i
        while j < n:
            k = skip_noncode(text, j, n)
            if k is not None:
                j = k
                continue
            if text[j] == c:
                depth += 1
            elif text[j] == close:
                depth -= 1
                if depth == 0:
                    return j + 1
            j += 1
        raise Refuse("unbalanced %s at offset %d" % (c, i))
    if c == "@" and i + 1 < n and text[i + 1] in "([":
        return _end(text, i + 1)
    k = skip_noncode(text, i, n)
    if k is not None:
        return k
    j = i
    while j < n and text[j] not in _WS and text[j] not in "()[]":
        j += 1
    return max(j, i + 1)


def _elems(text, s, e):
    """`[(start, end), ...]` for the top-level elements of the form at `[s, e)`, head included.
    A string is an element; a comment is not."""
    out, j = [], s + 1
    while j < e - 1:
        c = text[j]
        if c in _WS:
            j += 1
        elif c == ";":
            j = skip_noncode(text, j, e - 1)
        else:
            k = _end(text, j)
            out.append((j, k))
            j = k
    return out


def _forms(text, lo, hi):
    """Every parenthesised form inside `[lo, hi)` as `(start, end)`, outermost first."""
    out, stack, j = [], [], lo
    while j < hi:
        k = skip_noncode(text, j, hi)
        if k is not None:
            j = k
            continue
        if text[j] == "(":
            stack.append(j)
        elif text[j] == ")" and stack:
            out.append((stack.pop(), j + 1))
        j += 1
    return sorted(out)


def _ancestors(forms, pos):
    """The forms strictly containing `pos`, innermost first."""
    return sorted(((s, e) for (s, e) in forms if s < pos < e), key=lambda f: f[1] - f[0])


def _head(text, form):
    m = re.match(r"\(\s*([^\s()]+)", text[form[0]:form[1]])
    return m.group(1) if m else None


def _if_test(text, form):
    """The test of the `if` at `form`, as text; "" when `form` is not an `if` with a body."""
    if _head(text, form) != "if":
        return ""
    els = _elems(text, form[0], form[1])
    return text[els[1][0]:els[1][1]] if len(els) > 2 else ""


def _owner(text, pos):
    """`(kind, name)` of the top-level definition `pos` sits in: an instance, class or procedure."""
    best = None
    for m in re.finditer(r"^\((instance|class)\s+(\w+)|^\(procedure\s+\((\w+)", text, re.M):
        if m.start() > pos:
            break
        best = m
    if best is None:
        return None
    return ("procedure", best.group(3)) if best.group(3) else (best.group(1), best.group(2))


def _method_at(text, pos):
    """The name of the method `pos` sits in, or None."""
    best = None
    for m in re.finditer(r"^\t\(method\s+\((\w+)", text, re.M):
        if m.start() > pos:
            break
        best = m
    return best.group(1) if best else None


def _sources(dest):
    src = os.path.join(dest, "src")
    return {f[:-3]: os.path.join(src, f) for f in sorted(os.listdir(src)) if f.endswith(".sc")}


def _read(path):
    return open(path, errors="replace").read()


# --------------------------------------------------------------------------------------------
# the death boxes
# --------------------------------------------------------------------------------------------

def _death_hosts(ir):
    """What the analyzer reads as death, as `{(script number, name)}` plus the bare proc names."""
    hosts, procs = set(), set()
    for num, obj in vocab.derive_death_send(ir):
        hosts.add((num, obj))
    for _shape, obj, _meth in vocab.derive_death(ir):
        hosts.add((0, obj))
    procs |= set(vocab.derive_death_proc(ir))
    return hosts, procs


def _find_boxes(text):
    """Every `switch` over a dialog with a case that is the game's `restore:` and a case that sets
    a global to 1 (quit). -> [{switch, dialog, cases, restore, game, quit, values}]"""
    out = []
    for m in code_finditer(text, r"\(switch\b"):
        s = m.start()
        e = _end(text, s)
        els = _elems(text, s, e)
        if len(els) < 4 or text[els[1][0]] != "(":
            continue
        dialog = els[1]
        if _head(text, dialog) == "=":                     # `(= temp0 (Print ...))`: KQ6's inline boxes
            inner = _elems(text, dialog[0], dialog[1])
            if len(inner) != 3 or text[inner[2][0]] != "(":
                continue
            dialog = inner[2]
        restore = game = quit_g = None
        values = []
        for (cs, ce) in els[2:]:
            if text[cs] != "(":
                continue
            parts = _elems(text, cs, ce)
            if not parts:
                continue
            value = text[parts[0][0]:parts[0][1]]
            if re.fullmatch(r"-?\d+", value):
                values.append(int(value))
            body = [text[a:b] for (a, b) in parts[1:]]
            for b in body:                                 # KQ5 stops the death music first
                r = re.fullmatch(r"\(\s*(\w+)\s+restore:\s*\)", b)
                if r:
                    restore, game = value, r.group(1)
                q = re.fullmatch(r"\(=\s+(global\d+)\s+1\s*\)", b)
                if q:
                    quit_g = q.group(1)
        if restore is not None and quit_g is not None and re.fullmatch(r"-?\d+", restore):
            out.append({"switch": (s, e), "dialog": dialog, "cases": els[2:],
                        "restore": int(restore), "game": game, "quit": quit_g, "values": values})
    return out


SCREEN_WIDTH = 320
DIALOG_MARGIN = 8                   # each side; KQ5's four-button row is 304 wide and just fits


def _button_measure(dest):
    """`(width of the button the game makes for a label, gap between buttons)`, or None.

    Read off the game's own dialog code: `DButton setSize` measures the text in the class's own
    font, adds two and rounds up to sixteen; the dialog procedure then steps along by the button
    plus a gap. The glyph widths come out of the game's font resource."""
    owner = P._class_owner_title(dest, "DButton")
    if owner is None:
        return None
    text = _read(os.path.join(dest, "src", owner + ".sc"))
    m = re.search(r"^\(class\s+DButton\b", text, re.M)
    cls = text[m.start():_end(text, m.start())]
    font = re.search(r"\(properties\b[^)]*\bfont\s+(\d+)", cls)
    rounds = re.search(r"\(\+=\s*\[temp0 3\]\s*(\d+)\)\s*\(=\s*nsBottom[^\n]*\)\s*"
                       r"\(=\s*\[temp0 3\]\s*\(\*\s*\(/\s*\(\+\s*\[temp0 3\]\s*(\d+)\)\s*(\d+)\)\s*(\d+)\)\)", cls)
    gap = re.search(r"\(DButton new:\).*?nsRight:\)\s*(\d+)\)", text, re.S)
    if not (font and rounds and gap) or rounds.group(3) != rounds.group(4):
        return None
    add, bias, step = int(rounds.group(1)), int(rounds.group(2)), int(rounds.group(3))
    try:
        import sci_resource as R
        d = R.Sci0Game(dest).get(R.FONT, int(font.group(1)))
        n = d[2] | d[3] << 8
        glyph = [d[d[6 + 2 * i] | d[7 + 2 * i] << 8] for i in range(n)]
    except Exception:                                     # noqa: BLE001 -- no font, no measuring
        return None

    def width(label):
        w = sum(glyph[ord(ch)] for ch in label[1:-1] if ord(ch) < len(glyph))
        return (w + add + bias) // step * step
    return width, int(gap.group(1))


OTHER = "Other"                     # the second button of a two-step box: on to the game's own


class TooManyArguments(Exception):
    """The four-button dialog passes more arguments than the game's dialog procedure can take."""


def _dialog_arg_limit(dest):
    """How many arguments the game's dialog procedure can be given, or None when it has no limit.

    Sierra's procedure reads its arguments where they lie. The KQ5 subtitle patch replaces it
    with one that first copies them into a fixed array -- `(= [temp1036 i] [param1 i])` for
    every `i` below argc, into `[temp1036 20]`, with the saved count in the very next word. The
    game's own death box passes 19; with a fourth button it passes 21, the count is overwritten
    by an argument, and the box comes up as its text and nothing else (seen on the rig)."""
    owner = P._class_owner_title(dest, "DButton")
    if owner is None:
        return None
    text = _read(os.path.join(dest, "src", owner + ".sc"))
    for m in code_finditer(text, r"\(=\s*\[(temp\d+)\s+(temp\d+)\]\s*\[param1\s+(temp\d+)\]\s*\)"):
        if m.group(2) != m.group(3):
            continue
        head = text.rfind("(procedure (", 0, m.start())
        size = re.search(r"\[%s\s+(\d+)\]" % m.group(1), text[head:m.start()]) if head >= 0 else None
        if size:
            return int(size.group(1))
    return None


def _button_labels(restore_label, labels, measure):
    """`(the box's own labels, ours)` so that the row of buttons still fits the screen.

    Ours is the game's Restore label with the word changed, one pad character wider on each side
    where the box pads its labels at all: "Whoops!" is narrower than "Restore" in these fonts and
    would otherwise come out a size smaller, with the exclamation mark on the frame. If the row
    is then wider than the screen (KQ4's three buttons already fill it), every padded label
    gives up one pad character per side until it fits."""
    ours = restore_label.replace("Restore", LABEL) if "Restore" in restore_label else "{%s}" % LABEL
    pads = {m.group(1) for l in labels for m in [re.match(r"\{([^A-Za-z0-9{}\s])\1*[A-Za-z]", l)] if m}
    pad = pads.pop() if len(pads) == 1 else None
    if pad:
        ours = "{" + pad + ours[1:-1] + pad + "}"
    if measure is None:
        return list(labels), ours
    width, gap = measure

    def slimmer(label):
        inner = label[1:-1]
        if pad and len(inner) > 2 and inner[0] == pad and inner[-1] == pad:
            return "{" + inner[1:-1] + "}"
        return label

    row = list(labels) + [ours]
    while sum(width(l) + gap for l in row) > SCREEN_WIDTH - 2 * DIALOG_MARGIN:
        nxt = [slimmer(l) for l in row]
        if nxt == row:
            raise Refuse("four buttons do not fit across the screen")
        row = nxt
    return row[:-1], row[-1]


def _dialog_with_button(dialog, box, value, bitmap_xy=None, measure=None, limit=None, alone=False):
    """The dialog call with our button added FIRST, or raise Refuse.

    Two spellings in the corpus. The procedure dialog lists `<code> {label} <value>` triples in
    order (LSL2, KQ4, KQ5): ours goes ahead of the first. The Print object takes `addButton:` /
    `addButtonBM:` messages placed by pixel (KQ6, LB2, GK1): ours takes the first button's place
    and the others move along by their own pitch -- except painted buttons, which stay where the
    art puts them while ours goes at `bitmap_xy`."""
    els = _elems(dialog, 0, len(dialog))
    toks = [dialog[a:b] for (a, b) in els]
    if any(t in ("addButton:", "addButtonBM:") for t in toks):
        groups = []                                       # (selector index, [arg indices])
        for i, t in enumerate(toks):
            if i and re.fullmatch(r"[A-Za-z_][\w-]*:", t):
                groups.append([i, []])
            elif groups:
                groups[-1][1].append(i)
        buttons = [(i, args) for (i, args) in groups if toks[i] in ("addButton:", "addButtonBM:")]
        if not buttons:
            raise Refuse("no button messages in the dialog")
        spots = []                                        # (x element index, y element index)
        for (i, args) in buttons:
            if toks[i] == "addButtonBM:":
                if len(args) < 7:
                    raise Refuse("an addButtonBM: with %d arguments" % len(args))
                spots.append((args[5], args[6]))
            elif len(args) > 4:                           # value + a message tuple + x y [module]
                if len(args) < 7:
                    raise Refuse("an addButton: with %d arguments" % len(args))
                spots.append((args[5], args[6]))
            else:
                if len(args) < 4:
                    raise Refuse("an addButton: with %d arguments" % len(args))
                spots.append((args[2], args[3]))
        first = els[buttons[0][0]][0]
        painted = all(toks[i] == "addButtonBM:" for (i, _a) in buttons)
        if painted:
            if bitmap_xy is None:
                raise Refuse("painted buttons and no place worked out for a text one")
            ours = "addButton: %d {%s} %d %d\n" % (value, LABEL, bitmap_xy[0], bitmap_xy[1])
            return dialog[:first] + ours + dialog[first:]
        xs = [toks[x] for (x, _y) in spots]
        if len(xs) < 2 or not (re.fullmatch(r"-?\d+", xs[0]) and re.fullmatch(r"-?\d+", xs[-1])):
            raise Refuse("button positions are not plain numbers: %s" % xs)
        pitch = (int(xs[-1]) - int(xs[0])) // (len(xs) - 1)
        if pitch <= 0:
            raise Refuse("buttons are not laid out left to right: %s" % xs)
        ours = "addButton: %d {%s} %s %s\n" % (value, LABEL, xs[0], toks[spots[0][1]])
        changes = [(els[x][0], els[x][1], "(+ %d %s)" % (pitch, toks[x])) for (x, _y) in spots]
        changes.append((first, first, ours))
        # The row is one button wider. A box pinned to a column would run off the right edge
        # (KQ6's inline boxes sit at x = 63..70 and are already about centred), so it is centred
        # instead, the way the same game's death room asks for it: `posn: -1 y`.
        for i, t in enumerate(toks):
            if t == "posn:" and i + 1 < len(toks) and re.fullmatch(r"\d+", toks[i + 1]):
                changes.append((els[i + 1][0], els[i + 1][1], "-1"))
        new = dialog
        for (a, b, repl) in sorted(changes, reverse=True):  # right to left: offsets stay valid
            new = new[:a] + repl + new[b:]
        return new
    # the procedure dialog
    code = at = label = None
    for i in range(len(toks) - 2):
        if (re.fullmatch(r"\d+", toks[i]) and toks[i + 1].startswith("{")
                and toks[i + 2] == str(box["restore"])):
            code, label = toks[i], toks[i + 1]
            break
    if code is None:
        raise Refuse("no `<code> {label} %d` button in the dialog" % box["restore"])
    for i in range(len(toks) - 2):
        if toks[i] == code and toks[i + 1].startswith("{") and re.fullmatch(r"-?\d+", toks[i + 2]):
            at = els[i][0]
            break
    mine = [i + 1 for i in range(len(toks) - 2)
            if toks[i] == code and toks[i + 1].startswith("{") and re.fullmatch(r"-?\d+", toks[i + 2])]
    if alone:
        # the first box of a two-step death: the game's own dialog with its buttons taken out
        # and ours put in, beside one that leads on to the game's own box
        _theirs, ours = _button_labels(label, [toks[i] for i in mine], None)   # padded as the box pads
        other = ours.replace(LABEL, OTHER)
        changes = [(els[i - 1][0], els[i + 1][1], "") for i in mine]
        changes.append((at, at, "%s %s %d %s %s 0\n" % (code, ours, value, code, other)))
    else:
        theirs, ours = _button_labels(label, [toks[i] for i in mine], measure)
        if limit is not None and len(toks) - 1 + 3 > limit:
            raise TooManyArguments()
        changes = [(els[i][0], els[i][1], new_label) for i, new_label in zip(mine, theirs)
                   if new_label != toks[i]]
        changes.append((at, at, "%s %s %d\n" % (code, ours, value)))
    new = dialog
    for (a, b, repl) in sorted(changes, key=lambda c: (c[0], c[1]), reverse=True):
        new = new[:a] + repl + new[b:]
    return new


def _edit_box(text, box, bitmap_xy=None, measure=None, limit=None):
    """`(text, steps)`: `text` with the button and its case added at this box; `steps` is 1 for
    the ordinary four-button box and 2 where the game's dialog cannot carry four buttons."""
    s, e = box["switch"]
    ds, de = box["dialog"]
    dialog = text[ds:de]
    value = max(box["values"] + [0]) + 1
    first_case = box["cases"][0][0]
    case = "(%d\n(whoopsBack)\n)\n" % value
    try:
        with_button = _dialog_with_button(dialog, box, value, bitmap_xy, measure, limit)
        chosen, steps = "(if (whoopsReady)\n%s\nelse\n%s\n)" % (with_button, dialog), 1
    except TooManyArguments:
        first = _dialog_with_button(dialog, box, value, bitmap_xy, measure, limit, alone=True)
        chosen = "(if (and (whoopsReady) (== %s %d))\n%d\nelse\n%s\n)" % (first, value, value, dialog)
        steps = 2
    return text[:ds] + chosen + text[de:first_case] + case + text[first_case:], steps


# --------------------------------------------------------------------------------------------
# the command hooks
# --------------------------------------------------------------------------------------------

_USER_EVENT = (r"\$4000", r"16384")
_EGO_SEND = r"\(alterEgo\s+(?:setMotion:|setDirection:|handleEvent:)"
_SAID_SEND = r"\(self\s+said:"
MARK = "(whoopsMark)"


def _hook_user(text):
    """`(text, n)`: the User class with a recording made before every command it hands on."""
    cls = None
    for m in re.finditer(r"^\(class\s+User\b", text, re.M):
        cls = (m.start(), _end(text, m.start()))
    if cls is None:
        raise Refuse("no User class")
    forms = _forms(text, cls[0], cls[1])
    inserts = {}                                           # offset -> text to insert
    wraps = []                                             # (start, end) of sends to wrap
    gates = []
    for (s, e) in forms:
        if _head(text, (s, e)) != "if":
            continue
        els = _elems(text, s, e)
        if len(els) < 3:
            continue
        test = text[els[1][0]:els[1][1]]
        if re.search(r"\binput\b", test) and any(re.search(p + r"\b", test) for p in _USER_EVENT):
            gates.append((s, e))
            inserts[els[2][0]] = MARK + "\n"
    for m in code_finditer(text, _EGO_SEND + "|" + _SAID_SEND):
        p = m.start()
        if not (cls[0] <= p < cls[1]) or _method_at(text, p) not in ("doit", "handleEvent"):
            continue
        if any(s < p < e for (s, e) in gates):
            continue                                       # the gate already records
        send = (p, _end(text, p))
        up = _ancestors(forms, p)
        parent = up[0]
        phead = _head(text, parent)
        pels = _elems(text, parent[0], parent[1])
        in_test = (phead in ("and", "or", "not")
                   or (phead == "if" and len(pels) > 1 and pels[1][0] == p)
                   or (phead is None and pels and pels[0][0] == p
                       and len(up) > 1 and _head(text, up[1]) == "cond"))
        if in_test:
            wraps.append(send)
            continue
        want = r"\bcanInput\b" if text.startswith("(self", p) else r"\bcontrols\b"
        placed = False
        for anc in up:
            if _head(text, anc) != "if":
                continue
            els = _elems(text, anc[0], anc[1])
            if len(els) > 2 and els[2][0] <= p and re.search(want, text[els[1][0]:els[1][1]]):
                inserts[els[2][0]] = MARK + "\n"
                placed = True
                break
        if not placed:
            inserts[p] = MARK + "\n"
    if not inserts and not wraps:
        raise Refuse("the User class hands no command on in a shape this reads")
    edits = [(at, at, ins) for at, ins in inserts.items()]
    edits += [(s, e, "(and %s %s)" % (MARK, text[s:e])) for (s, e) in wraps]
    for (s, e, new) in sorted(edits, reverse=True):
        text = text[:s] + new + text[e:]
    return text, len(edits)


# --------------------------------------------------------------------------------------------
# the game's own save and restore, as statements a procedure can run
# --------------------------------------------------------------------------------------------

def _kernel_call(text, name):
    """`(start, end, [argument text, ...])` of the first real call to kernel function `name`."""
    for m in code_finditer(text, r"\(%s\b" % name):
        s = m.start()
        e = _end(text, s)
        els = _elems(text, s, e)
        return s, e, [text[a:b] for (a, b) in els[1:]]
    return None


def _save_forms(dest, game):
    """What the game's own Game class does to save and to restore, rewritten to run from a
    procedure: {save(slot, desc), check(slot), restore(slot), pre, temps, name, objects}."""
    owner = P._class_owner_title(dest, "Game")
    if owner is None:
        raise Refuse("no Game class")
    gtext = _read(os.path.join(dest, "src", owner + ".sc"))
    saver = None
    for title, path in _sources(dest).items():
        t = _read(path)
        got = _kernel_call(t, "GetSaveFiles")
        if got and len(got[2]) == 3:
            saver = (title, got[2])
            break
    if saver is None:
        raise Refuse("no script lists the saved games (GetSaveFiles)")
    name = saver[1][0]                                     # how the game names itself to the kernel
    objects = bool(re.fullmatch(r"\(\s*\w+\s+data:\s*\)", saver[1][1]))

    def outside(stmt):                                     # a Game-method statement, run elsewhere
        return re.sub(r"\bself\b", game, stmt)

    sv = _kernel_call(gtext, "SaveGame")
    rs = _kernel_call(gtext, "RestoreGame")
    ck = _kernel_call(gtext, "CheckSaveGame")
    if not (sv and rs and ck) or len(sv[2]) < 3 or len(rs[2]) < 2 or len(ck[2]) < 2:
        raise Refuse("the Game class does not save and restore in a shape this reads")
    slot_var = rs[2][1]
    if not re.fullmatch(r"\w+", slot_var):
        raise Refuse("the restored slot is not a plain variable: %s" % slot_var)

    forms = _forms(gtext, 0, len(gtext))
    pre = []
    up = _ancestors(forms, rs[0])
    check_if = next((a for a in up if "CheckSaveGame" in _if_test(gtext, a)), None)
    if check_if is None:
        raise Refuse("RestoreGame is not under a CheckSaveGame test")
    inner = [gtext[a:b] for (a, b) in _elems(gtext, check_if[0], check_if[1])[2:]
             if b <= rs[0]]
    chosen_if = next((a for a in _ancestors(forms, check_if[0])
                      if "Restore doit:" in _if_test(gtext, a)), None)
    outer = []
    if chosen_if is not None:
        outer = [gtext[a:b] for (a, b) in _elems(gtext, chosen_if[0], chosen_if[1])[2:]
                 if b <= check_if[0]]
    pre = [outside(s) for s in outer + inner]
    temps = sorted({int(n) for s in pre for n in re.findall(r"\btemp(\d+)\b", s)}
                   | ({int(slot_var[4:])} if re.fullmatch(r"temp\d+", slot_var) else set()))

    def call(fn, args):
        return "(%s %s)" % (fn, " ".join(args))

    return {
        "name": name, "objects": objects, "slot": slot_var, "pre": pre, "temps": temps,
        "save": lambda slot, desc: call("SaveGame", [name, slot, desc] + sv[2][3:]),
        "check": lambda slot: call("CheckSaveGame", [name, slot] + ck[2][2:]),
        "restore": lambda slot: call("RestoreGame", [name, slot] + rs[2][2:]),
    }


# --------------------------------------------------------------------------------------------
# when NOT to record: the game is already showing a death
# --------------------------------------------------------------------------------------------

def _portable(test):
    """True when a test reads only globals, numbers and public procedures -- things that mean
    the same from the main script as from the room it was written in."""
    return re.sub(r"\bglobal\d+\b|\bproc\d+_\d+\b|\$[0-9a-fA-F]+|-?\b\d+\b|\b(?:and|or|not)\b"
                  r"|==|!=|<=|>=|[<>&|+\-*/()\s]", "", test) == ""


def _death_rooms(dest, boxes_by_title, nums):
    """`{script number: condition or None}` for rooms that show a death box as part of their own
    start-up: the box sits in the room's `init`, or in a script that `init` starts.

    The condition is the test `init` makes before starting that script, when there is one and it
    is portable. KQ6's room 640 is two rooms in one: the gate of the Land of the Dead, which
    the living Alexander visits, and the death cartoon, which `init` starts only
    `(if (proc913_0 44)` -- when the "dead" flag is up. Without the condition a command given
    at the gate in the ordinary course of play would never be recorded."""
    out = {}
    for title, (text, boxes) in boxes_by_title.items():
        if nums.get(title) in (None, 0):
            continue
        forms = None
        for box in boxes:
            pos = box["switch"][0]
            kind_name = _owner(text, pos)
            if kind_name is None:
                continue
            _kind, host = kind_name
            if _method_at(text, pos) == "init":
                out[nums[title]] = None
                continue
            for m in code_finditer(text, r"\(\w+\s+setScript:\s+%s\b" % re.escape(host)):
                if _method_at(text, m.start()) != "init":
                    continue
                forms = forms or _forms(text, 0, len(text))
                cond = None
                for anc in _ancestors(forms, m.start()):
                    test = _if_test(text, anc)
                    if not test:
                        continue
                    if _method_at(text, anc[0]) != "init":
                        break
                    at_else = depth1_else(text, anc[0], anc[1])
                    then = at_else is None or m.start() < at_else
                    if _portable(test):
                        cond = test if then else "(not %s)" % test
                    break
                out[nums[title]] = cond if nums[title] not in out or out[nums[title]] is not None else None
    return out


def _guards(dest, ir, main_text, boxes_by_title, nums):
    """Conditions under which a command must not be recorded, as source expressions."""
    out = []
    room_g = X.current_room_global(ir)
    rooms = _death_rooms(dest, boxes_by_title, nums)
    if rooms and room_g is None:
        raise Refuse("death rooms %s and no current-room global" % sorted(rooms))
    for n in sorted(rooms):
        here = "(== global%d %d)" % (room_g, n)
        out.append("(and %s %s)" % (here, rooms[n]) if rooms[n] else here)
    text, boxes = boxes_by_title.get("Main", (main_text, []))
    starts = []                                            # (offset, guard) of a death script's start
    for box in boxes:                                      # a death script running out of Main
        kind_name = _owner(text, box["switch"][0])
        if kind_name and kind_name[0] == "instance":
            for m in code_finditer(text, r"\((\w+)\s+setScript:\s+%s\s*\)" % re.escape(kind_name[1])):
                starts.append(m.start())
                out.append("(== (%s script:) %s)" % (m.group(1), kind_name[1]))
    # the "you are dead" global, where the game has one -- but only a test that really leads to a
    # death box: it encloses one, or it starts the script that shows one. (KQ6's debug flag is
    # also "tested on the way to Restore", in a handler that has no box.)
    forms = _forms(text, 0, len(text))
    for shape, _obj, _meth in vocab.derive_death(ir):
        g, v = shape if isinstance(shape, tuple) and len(shape) == 2 else (None, None)
        if g is None:
            continue
        want = r"\bglobal%d\b" % g
        leads = [b["switch"][0] for b in boxes] + starts
        for f in forms:
            test = _if_test(text, f)
            if test and re.search(want, test) and any(f[0] < at < f[1] for at in leads):
                out.append("global%d" % g if v is None else "(== global%d %d)" % (g, v))
                break
    seen, uniq = set(), []
    for g in out:
        if g not in seen:
            seen.add(g)
            uniq.append(g)
    return uniq


# --------------------------------------------------------------------------------------------
# the procedures
# --------------------------------------------------------------------------------------------

def _stamp_lines(stamp):
    return ["(= %s (+ (* %s 31) (GetTime 1) (GetTime) 1))" % (stamp, stamp),
            "(if (not %s)" % stamp, "(= %s 1)" % stamp, ")"]


def _procedures(forms, game, guards, stamp, desc_global):
    """Source text of the four procedures, in the dialect the game's own Save dialog uses."""
    slot = forms["slot"]
    temps = sorted(set(forms["temps"]) | ({int(slot[4:])} if slot.startswith("temp") else set()))
    back_tmp = " ".join("temp%d" % i for i in range((max(temps) + 1) if temps else 1))
    if not slot.startswith("temp"):
        back_tmp += " " + slot
    guard = ["(if (or %s)" % " ".join(guards), "(return 1)", ")"] if len(guards) > 1 else \
            (["(if %s" % guards[0], "(return 1)", ")"] if guards else [])
    back = (["(procedure (whoopsBack &tmp %s)" % back_tmp,
             "(if (or (not %s) (== (= %s (whoopsSlot 0)) -1))" % (stamp, slot), "(return)", ")",
             "(if (not %s)" % forms["check"](slot), "(return)", ")"]
            + forms["pre"] + [forms["restore"](slot), ")"])
    ready = ["(procedure (whoopsReady)",
             "(return (and %s (!= (whoopsSlot 0) -1)))" % stamp, ")"]
    if forms["objects"]:
        # strings and arrays are objects (SCI2): the description lives in one string kept for
        # good, so that a recording does not carry a string nothing will ever free
        d = desc_global
        fmt = ["(if (not %s)" % d, "(= %s (Str new: 40))" % d, ")",
               "(%s format: {%s} %s)" % (d, NAME_FORMAT, stamp)]
        slot_p = (["(procedure (whoopsSlot param1 &tmp temp0 temp1 temp2 temp3 temp4 temp5)",
                   "(= temp2 -1)",
                   "(if (not param1)"] + fmt + [")",
                   "(= temp3 (Str new: 720))",
                   "(= temp4 (IntArray new: 21))",
                   "(= temp5 (Str new: 36))",
                   "(= temp0 (GetSaveFiles %s (temp3 data:) (temp4 data:)))" % forms["name"],
                   "(for ((= temp1 0)) (< temp1 temp0) ((++ temp1))",
                   "(temp5 copyToFrom: 0 temp3 (* temp1 36) 36)",
                   "(if param1", "(temp5 at: %d 0)" % len(PREFIX), ")",
                   "(if (if param1 (temp5 compare: {%s}) else (temp5 compare: %s))" % (PREFIX, d),
                   "(= temp2 (temp4 at: temp1))", "(break)", ")",
                   ")",
                   "(if (and param1 (== temp2 -1) (>= temp0 0) (< temp0 20))",
                   "(for ((= temp2 0)) 1 ((++ temp2))",
                   "(for ((= temp1 0)) (< temp1 temp0) ((++ temp1))",
                   "(breakif (== temp2 (temp4 at: temp1)))", ")",
                   "(if (== temp1 temp0)", "(break)", ")",
                   ")",
                   ")",
                   "(temp3 dispose:)", "(temp4 dispose:)", "(temp5 dispose:)",
                   "(return temp2)", ")"])
        mark = (["(procedure (whoopsMark &tmp temp0)"] + guard
                + ["(if (!= (= temp0 (whoopsSlot 1)) -1)"] + _stamp_lines(stamp) + fmt
                + ["(if (not %s)" % forms["save"]("temp0", "(%s data:)" % d),
                   "(= %s 0)" % stamp, ")",
                   ")", "(return 1)", ")"])
    else:
        # strings are buffers on the stack, sized as the game's own Save dialog sizes them:
        # twenty names of 36 bytes and their numbers
        slot_p = (["(procedure (whoopsSlot param1 &tmp temp0 temp1 temp2 [temp3 361] [temp364 21]"
                   " [temp385 20] [temp405 20])",
                   "(if (< (= temp0 (GetSaveFiles %s @temp3 @temp364)) 0)" % forms["name"],
                   "(return -1)", ")",
                   "(if (not param1)", "(Format @temp405 {%s} %s)" % (NAME_FORMAT, stamp), ")",
                   "(for ((= temp1 0)) (< temp1 temp0) ((++ temp1))",
                   "(StrCpy @temp385 @[temp3 (* temp1 18)])",
                   "(if param1", "(= [temp385 %d] 0)" % (len(PREFIX) // 2), ")",
                   "(if (if param1 (not (StrCmp @temp385 {%s})) else (not (StrCmp @temp385 @temp405)))"
                   % PREFIX,
                   "(return [temp364 temp1])", ")",
                   ")",
                   "(if (or (not param1) (>= temp0 20))", "(return -1)", ")",
                   "(for ((= temp2 0)) 1 ((++ temp2))",
                   "(for ((= temp1 0)) (< temp1 temp0) ((++ temp1))",
                   "(breakif (== temp2 [temp364 temp1]))", ")",
                   "(if (== temp1 temp0)", "(break)", ")",
                   ")",
                   "(return temp2)", ")"])
        mark = (["(procedure (whoopsMark &tmp temp0 [temp1 20])"] + guard
                + ["(if (!= (= temp0 (whoopsSlot 1)) -1)"] + _stamp_lines(stamp)
                + ["(Format @temp1 {%s} %s)" % (NAME_FORMAT, stamp),
                   "(if (not %s)" % forms["save"]("temp0", "@temp1"),
                   "(= %s 0)" % stamp, ")",
                   ")", "(return 1)", ")"])
    return "\n\n" + "\n\n".join("\n".join(p) for p in (slot_p, mark, ready, back)) + "\n"


def _add_public(text):
    """Main's export table with the three entry points appended."""
    m = re.search(r"^\(public\b", text, re.M)
    if m is None:
        raise Refuse("the main script declares no exports")
    s, e = m.start(), _end(text, m.start())
    entries = re.findall(r"^\s*([\w-]+)\s+(\d+)\s*$", text[s:e], re.M)
    if not entries:
        raise Refuse("the main script's export table is not `name number` lines")
    nxt = max(int(n) for _name, n in entries) + 1
    lines = "".join("\t%s %d\n" % (name, nxt + i) for i, name in enumerate(PUBLIC))
    close = text.rfind(")", s, e)
    return text[:close] + lines + text[close:]


# --------------------------------------------------------------------------------------------
# installing it into an assembled project
# --------------------------------------------------------------------------------------------

def _next_global(dest):
    """The first global index past everything the project declares or refers to, right now."""
    highest = -1
    for path in _sources(dest).values():
        for g in re.findall(r"\bglobal(\d+)\b", _read(path)):
            highest = max(highest, int(g))
    return highest + 1


def _bitmap_spot(dialog):
    """Where a text button goes in a box whose own buttons are painted: above the first, at its
    left edge. (GK1's box leaves its top rows empty; see docs/WHOOPS-DESIGN.md.)"""
    els = _elems(dialog, 0, len(dialog))
    toks = [dialog[a:b] for (a, b) in els]
    for i, t in enumerate(toks):
        if t == "addButtonBM:" and i + 7 < len(toks):
            x, y = toks[i + 6], toks[i + 7]
            if re.fullmatch(r"-?\d+", x) and re.fullmatch(r"-?\d+", y):
                return int(x), max(0, int(y) - 16)
    return None


def install(dest, titles_by_num, ir=None):
    """Add Whoops! to the project at `dest`. -> edit rows, one per file touched; a single
    `applied: False` row with the reason when a derivation fails (and then NOTHING is changed).

    ⛔ AFTER every guard and the mode chooser are in: the stamp global is the first index past
    everything the project refers to at that moment, and a guard applied later would claim the
    same word for its warned bits."""
    ir = ir if ir is not None else P._IR
    nums = {t: n for n, t in titles_by_num.items()}
    paths = _sources(dest)
    try:
        if "Main" not in paths:
            raise Refuse("no main script")
        hosts, procs = _death_hosts(ir)
        boxes_by_title = {}
        game = quit_g = None
        for title, path in paths.items():
            text = _read(path)
            keep = []
            for box in _find_boxes(text):
                kn = _owner(text, box["switch"][0])
                if kn is None:
                    continue
                kind, name = kn
                if not ((kind == "procedure" and name in procs)
                        or (kind != "procedure" and (nums.get(title), name) in hosts)):
                    continue                               # a Restore dialog that is not a death
                keep.append(box)
                game, quit_g = box["game"], box["quit"]
            if keep:
                boxes_by_title[title] = (text, keep)
        if not boxes_by_title:
            raise Refuse("no death box found")
        want_quit = vocab.derive_quit_global(ir)
        if isinstance(want_quit, int) and quit_g != "global%d" % want_quit:
            raise Refuse("the box's quit global %s is not the game's (global%s)" % (quit_g, want_quit))
        if any(b["game"] != game for (_t, bs) in boxes_by_title.values() for b in bs):
            raise Refuse("the death boxes restore through different objects")

        user_title = P._class_owner_title(dest, "User")
        if user_title is None:
            raise Refuse("no User class")
        user_text, n_hooks = _hook_user(_read(paths[user_title]))

        forms = _save_forms(dest, game)
        stamp_n = _next_global(dest)
        stamp, desc_g = "global%d" % stamp_n, "global%d" % (stamp_n + 1)
        main_text = _read(paths["Main"])
        guards = _guards(dest, ir, main_text, boxes_by_title, nums)
        procs_text = _procedures(forms, game, guards, stamp, desc_g)

        new = {}
        measure = _button_measure(dest)
        limit = _dialog_arg_limit(dest)
        two_step = set()
        for title, (text, boxes) in boxes_by_title.items():
            for box in sorted(boxes, key=lambda b: b["switch"][0], reverse=True):
                dialog = text[box["dialog"][0]:box["dialog"][1]]
                text, steps = _edit_box(text, box, _bitmap_spot(dialog), measure, limit)
                if steps == 2:
                    two_step.add(title)
            new[title] = text
        new[user_title] = user_text if user_title not in new else None
        if new[user_title] is None:
            raise Refuse("the User class and a death box share a file")
        main = new.get("Main", main_text)
        main = _add_public(main) + procs_text
        for num in sorted({int(n) for g in guards for n in re.findall(r"\bproc(\d+)_\d+\b", g)}):
            if num and num in titles_by_num:
                main = P._ensure_use(main, titles_by_num[num])
        if forms["objects"]:
            for cls in ("Str", "IntArray"):
                owner = P._class_owner_title(dest, cls)
                if owner is None:
                    raise Refuse("no %s class" % cls)
                main = P._ensure_use(main, owner)
        new["Main"] = main
        for title in new:
            if title != "Main":
                new[title] = P._ensure_use(new[title], "Main")
    except Refuse as why:
        return [{"applied": False, "title": "Main", "ui": "whoops", "why": str(why)}]

    for title, text in new.items():
        open(paths[title], "w").write(text)
    P._declare_missing_globals(os.path.join(dest, "src"))
    rows = []
    for title in sorted(new):
        what = []
        if title in boxes_by_title:
            what.append("%d death box(es)" % len(boxes_by_title[title][1])
                        + (" IN TWO STEPS (the dialog takes %d arguments at most)" % limit
                           if title in two_step else ""))
        if title == user_title:
            what.append("%d command hook(s)" % n_hooks)
        if title == "Main":
            what.append("record/go-back procedures, %s%s; no recording while %s"
                        % (stamp, " + " + desc_g if forms["objects"] else "",
                           " or ".join(guards) or "(never held back)"))
        rows.append({"applied": True, "title": title, "ui": "whoops", "why": "; ".join(what)})
    return rows
