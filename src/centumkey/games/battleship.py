"""Battleship on the pad's 10x10 grid -- the board at exactly its own size.

Place five ships by pressing each one's two ends, then trade shots with the
computer until one fleet is gone.

ONE BOARD, NOT TWO. The pad shows the computer's ocean and stays there: unshot
water, your misses, your hits, and the ships you have sunk. Your own fleet is
not on it, because the two grids are different coordinate spaces and overlaying
them would make every cell a two-variable read -- the opposite of a board you
can glance at. Instead your ocean appears for a moment when it is fired on, and
the board goes back to being theirs. You placed your ships; you know where they
are. What you need to see is the splash.
"""
import random
import time

from .pad import (
    CELLS,
    POLL_S,
    SIDE,
    borrowed_pad,
    poll_key,
    read_matrix,
    write_colours,
)

# Length and name, longest first -- the order they are asked for.
FLEET = (
    (5, "Carrier"),
    (4, "Battleship"),
    (3, "Cruiser"),
    (3, "Submarine"),
    (2, "Destroyer"),
)
FLEET_CELLS = sum(length for length, _ in FLEET)        # 17


def ship_cells(bow, stern, length):
    """The cells spanned by two pressed ends, or None if they are not a ship.

    Rejects diagonals, spans of the wrong length, and anything off the board.
    The ends may be pressed in either order: a player reaching for a ship does
    not think about which end is the bow.
    """
    (bow_row, bow_col), (stern_row, stern_col) = bow, stern
    if not all(0 <= v < SIDE for v in (bow_row, bow_col, stern_row, stern_col)):
        return None
    if bow_row == stern_row:
        low, high = sorted((bow_col, stern_col))
        cells = tuple((bow_row, col) for col in range(low, high + 1))
    elif bow_col == stern_col:
        low, high = sorted((bow_row, stern_row))
        cells = tuple((row, bow_col) for row in range(low, high + 1))
    else:
        return None
    return cells if len(cells) == length else None


def ship_at(fleet, cell):
    """The ship occupying a cell, or None for open water."""
    for ship in fleet:
        if cell in ship:
            return ship
    return None


def is_sunk(ship, hits):
    return all(cell in hits for cell in ship)


def all_sunk(fleet, hits):
    return all(is_sunk(ship, hits) for ship in fleet)


def random_fleet(rng=None):
    """A legal fleet, placed by rejection. Takes an rng so a game can be replayed."""
    rng = rng or random.Random()
    fleet = []
    taken = set()
    for length, _ in FLEET:
        while True:
            if rng.random() < 0.5:
                row, col = rng.randrange(SIDE), rng.randrange(SIDE - length + 1)
                cells = tuple((row, col + i) for i in range(length))
            else:
                row, col = rng.randrange(SIDE - length + 1), rng.randrange(SIDE)
                cells = tuple((row + i, col) for i in range(length))
            if not taken.intersection(cells):
                fleet.append(cells)
                taken.update(cells)
                break
    return fleet


def neighbours(cell):
    """The four orthogonal neighbours that are still on the board.

    Battleship does NOT wrap -- unlike Life on this same grid, where the torus
    is the point. A ship at the edge has three sides, and the computer must not
    waste shots probing off it.
    """
    row, col = cell
    for d_row, d_col in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = row + d_row, col + d_col
        if 0 <= r < SIDE and 0 <= c < SIDE:
            yield (r, c)


def next_target(shots, live_hits, rng=None):
    """Where the computer fires next: work outward from a wounded ship, or hunt.

    `live_hits` is the hits belonging to ships not yet sunk -- the caller drops
    a ship's cells once it goes down, because a real opponent is told when a
    ship sinks and stops probing around the wreck.

    Candidates are sorted before the draw so a seeded rng replays a whole game.
    """
    rng = rng or random.Random()
    candidates = sorted({n for hit in live_hits for n in neighbours(hit)} - shots)
    if not candidates:
        candidates = sorted({(r, c) for r in range(SIDE) for c in range(SIDE)} - shots)
    return rng.choice(candidates) if candidates else None


# Their ocean, which the board shows almost all of the time.
WATER = (170, 255, 255)      # blue
MISS = (170, 110, 255)       # the same blue washed out -- the Life trick again
HIT = (35, 255, 255)         # amber
SUNK = (85, 255, 255)        # green

# Your ocean, shown only while a shot of theirs is landing. It has the grid to
# itself, so it can reuse hues without ambiguity: the two boards never coexist.
MY_SHIP = (85, 255, 255)     # green
MY_DAMAGE = (35, 255, 255)   # amber
MY_WRECK = (210, 255, 255)   # magenta

# A fully unsaturated colour renders WHITE on this pad -- the quirk that cost an
# afternoon when DARK = (0, 0, 0) lit up the whole board in Lights Out. Here it
# is the brightest thing available, which is exactly what a splash wants.
FLASH = (0, 0, 0)

BLINK_S = 0.25               # slow enough to read as blinking, not flickering
SPLASH_S = 1.2
SWEEP_S = 0.05

NAMES = [name for _, name in FLEET]


class Quit(Exception):
    """The player pressed q. Raised anywhere, caught once, in play()."""


class Restart(Exception):
    """The player pressed r during placement. Caught by place_fleet()."""


def next_press(fd, was_pressed, allow_restart=False):
    """Wait for a newly pressed key. Returns (cell, the current pressed set).

    Watches the host keyboard at the same time, because the pad has nowhere to
    put a quit key: all 100 of its keys are the board.
    """
    while True:
        key = poll_key()
        if key == "q":
            raise Quit
        if key == "r" and allow_restart:
            raise Restart
        pressed = read_matrix(fd)
        new = sorted(pressed - was_pressed)
        if new:
            return new[0], pressed
        was_pressed = pressed
        time.sleep(POLL_S)


def paint(fd, colour_of):
    """Push one frame, given a function from cell to colour."""
    write_colours(fd, [colour_of((i // SIDE, i % SIDE)) for i in range(CELLS)])


def render_theirs(fd, shots, hits, sunk):
    def colour_of(cell):
        if cell in sunk:
            return SUNK
        if cell in hits:
            return HIT
        return MISS if cell in shots else WATER
    paint(fd, colour_of)


def render_mine(fd, fleet, shots, hits, sunk, flash=None):
    placed = {cell for ship in fleet for cell in ship}

    def colour_of(cell):
        if cell == flash:
            return FLASH
        if cell in sunk:
            return MY_WRECK
        if cell in hits:
            return MY_DAMAGE
        if cell in placed:
            return MY_SHIP
        return MISS if cell in shots else WATER
    paint(fd, colour_of)


def blink(fd, render, cell, seconds=SPLASH_S):
    """Hold a frame with one cell blinking, then leave it steady.

    Brightness is the channel the firmware takes away, so a splash cannot be
    made to stand out by being brighter. Time is still ours.
    """
    end = time.monotonic() + seconds
    lit = True
    while time.monotonic() < end:
        render(flash=cell if lit else None)
        lit = not lit
        time.sleep(BLINK_S)
    render(flash=None)
    time.sleep(0.4)          # let the settled board be seen before it goes back


def sweep(fd, colour):
    """Fill the board a row at a time -- the end of a game, either way."""
    for row in range(SIDE):
        write_colours(fd, [colour if i // SIDE <= row else WATER for i in range(CELLS)])
        time.sleep(SWEEP_S)
    time.sleep(0.4)


def place_fleet(fd):
    """Two presses per ship: its two ends. Returns the fleet, in FLEET order."""
    while True:
        try:
            return place_fleet_once(fd)
        except Restart:
            print("\nstarting placement over")


def place_fleet_once(fd):
    fleet, taken, was = [], set(), set()

    def show(pending=None):
        placed = {cell for ship in fleet for cell in ship}
        paint(fd, lambda cell: FLASH if cell == pending
              else MY_SHIP if cell in placed else WATER)

    show()
    for length, name in FLEET:
        while True:
            print(f"  {name} ({length}): press its two ends")
            bow, was = next_press(fd, was, allow_restart=True)
            show(pending=bow)
            stern, was = next_press(fd, was, allow_restart=True)
            cells = ship_cells(bow, stern, length)
            if cells is None:
                reason = f"not a straight run of {length}"
            elif taken.intersection(cells):
                reason = "overlaps a ship already placed"
            else:
                fleet.append(cells)
                taken.update(cells)
                show()
                break
            print(f"    {reason} -- try again")
            for _ in range(2):
                paint(fd, lambda cell: FLASH if cell in (bow, stern) else WATER)
                time.sleep(BLINK_S)
                show()
                time.sleep(BLINK_S)
    return fleet


def play(fd, seed=None):
    """Run the game on an already-open pad handle.

    The caller owns the handle and closes it; `borrowed_pad` restores what the
    game borrowed but does not close, so there is exactly one owner.
    """
    rng = random.Random(seed)
    with borrowed_pad(fd):
        try:
            print("Battleship -- place five ships, then trade shots with the computer.")
            print("  press a ship's two ends to place it      r  place them again")
            print("  press a cell to fire                     q  quit")
            mine = place_fleet(fd)
            theirs = random_fleet(rng)

            my_shots, my_hits, my_sunk = set(), set(), set()
            their_shots, their_hits, their_sunk = set(), set(), set()
            was = set()

            print("\nfleet placed. The board is THEIR ocean now -- fire away.")
            render_theirs(fd, my_shots, my_hits, my_sunk)

            while True:
                cell, was = next_press(fd, was)
                if cell in my_shots:
                    continue          # already fired there; a fat finger is not a turn
                my_shots.add(cell)
                ship = ship_at(theirs, cell)
                if ship is None:
                    print("  miss")
                else:
                    my_hits.add(cell)
                    if is_sunk(ship, my_hits):
                        my_sunk.update(ship)
                        print(f"  HIT -- their {NAMES[theirs.index(ship)]} is sunk")
                    else:
                        print("  hit")
                render_theirs(fd, my_shots, my_hits, my_sunk)
                if all_sunk(theirs, my_hits):
                    print(f"\nyou win -- their fleet gone in {len(my_shots)} shots")
                    sweep(fd, SUNK)
                    break

                # Their turn. The board becomes yours for a moment, and the
                # shot blinks on it, then it goes back to being their ocean.
                target = next_target(their_shots, their_hits - their_sunk, rng)
                their_shots.add(target)
                struck = ship_at(mine, target)
                if struck is None:
                    print("  they miss")
                else:
                    their_hits.add(target)
                    name = NAMES[mine.index(struck)]
                    print(f"  they sank your {name}" if is_sunk(struck, their_hits)
                          else f"  they hit your {name}")
                    if is_sunk(struck, their_hits):
                        their_sunk.update(struck)
                blink(fd,
                      lambda flash: render_mine(fd, mine, their_shots, their_hits,
                                                their_sunk, flash),
                      target)
                if all_sunk(mine, their_hits):
                    print(f"\nyour fleet is gone, after {len(their_shots)} of their shots")
                    sweep(fd, MY_WRECK)
                    break
                render_theirs(fd, my_shots, my_hits, my_sunk)

        except (Quit, KeyboardInterrupt):
            print("\nquitting")
    return 0
