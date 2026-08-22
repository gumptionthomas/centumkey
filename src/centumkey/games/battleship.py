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


# WHICH BOARD you are looking at is carried by SATURATION -- the signal Life
# measured as legible across a desk -- and WHAT A CELL HOLDS is carried by hue.
# The vocabulary is the same on both: green is a ship cell you can see, amber is
# a cell that has been hit, cyan is water somebody has already shot at.
#
# That split is what makes two boards fit on one grid. The alternative, packing
# both oceans into every cell at once, is encodable and unreadable: cell (3,4)
# would have to say what you fired at on their ocean AND what is sitting on
# yours, and a board you decode is not a board you glance at.
WATER, MISS, HIT, SHIP = "water", "miss", "hit", "ship"
HUES = {WATER: 170, MISS: 128, HIT: 35, SHIP: 85}      # blue, cyan, amber, green
THEIR_SATURATION = 255
MY_SATURATION = 110

# A fully unsaturated colour renders WHITE on this pad -- the quirk that cost an
# afternoon when DARK = (0, 0, 0) lit up the whole board in Lights Out. It is the
# brightest thing available, which is exactly what a splash wants, and it sits
# outside the palette so it can never be read as a state.
FLASH = (0, 0, 0)

BLINK_S = 0.25               # slow enough to read as blinking, not flickering
SPLASH_S = 1.2
SETTLE_S = 0.4
SWEEP_S = 0.05

NAMES = [name for _, name in FLEET]


def colour(state, mine=False):
    """The HSV for a cell: hue says what it holds, saturation says whose it is."""
    return (HUES[state], MY_SATURATION if mine else THEIR_SATURATION, 255)


class Quit(Exception):
    """The player pressed q. Raised anywhere, caught once, in play()."""


class Restart(Exception):
    """The player pressed r during placement. Caught by place_fleet()."""


def next_event(fd, was_pressed, keys=()):
    """Wait for a pad press or one of `keys`. Returns (cell, key, pressed).

    Exactly one of cell and key is set. The host keyboard is watched alongside
    the pad because the pad has nowhere to put a control: all 100 of its keys
    are the board.
    """
    while True:
        key = poll_key()
        if key == "q":
            raise Quit
        if key in keys:
            return None, key, was_pressed
        pressed = read_matrix(fd)
        new = sorted(pressed - was_pressed)
        if new:
            return new[0], None, pressed
        was_pressed = pressed
        time.sleep(POLL_S)


def paint(fd, colour_of):
    """Push one frame, given a function from cell to colour."""
    write_colours(fd, [colour_of((i // SIDE, i % SIDE)) for i in range(CELLS)])


def render_theirs(fd, shots, hits, sunk):
    """Their ocean: what you have learned by shooting at it."""
    def state_of(cell):
        if cell in sunk:
            return SHIP              # a sunk ship is the only one you can see
        if cell in hits:
            return HIT
        return MISS if cell in shots else WATER
    paint(fd, lambda cell: colour(state_of(cell)))


def render_mine(fd, fleet, shots, hits, flash=None):
    """Your ocean: your fleet, and what they have managed to do to it."""
    placed = {cell for ship in fleet for cell in ship}

    def colour_of(cell):
        if cell == flash:
            return FLASH
        if cell in hits:
            return colour(HIT, mine=True)
        if cell in placed:
            return colour(SHIP, mine=True)
        return colour(MISS if cell in shots else WATER, mine=True)
    paint(fd, colour_of)


def blink(render, cell, seconds=SPLASH_S):
    """Hold a board with one cell blinking, then leave it steady for a beat.

    Brightness is the one channel the firmware takes away, so a splash cannot be
    made to stand out by being brighter. Time is still ours, and a blink on an
    otherwise still board is unmissable.
    """
    end = time.monotonic() + seconds
    lit = True
    while time.monotonic() < end:
        render(flash=cell if lit else None)
        lit = not lit
        time.sleep(BLINK_S)
    render(flash=None)
    time.sleep(SETTLE_S)         # let the settled board be seen before it flips


def sweep(fd, filled):
    """Fill the board a row at a time -- the end of a game, either way."""
    background = colour(WATER)
    for row in range(SIDE):
        write_colours(fd, [filled if i // SIDE <= row else background
                           for i in range(CELLS)])
        time.sleep(SWEEP_S)
    time.sleep(SETTLE_S)


def place_fleet(fd):
    """Two presses per ship: its two ends. Returns the fleet, in FLEET order."""
    while True:
        try:
            return place_fleet_once(fd)
        except Restart:
            print("\nstarting placement over")


def place_fleet_once(fd):
    fleet, taken, was = [], set(), set()

    # Placement draws YOUR ocean, so it is drawn washed out, like your ocean is
    # for the rest of the game. The board saturating as the first shot is fired
    # is then the same signal as every later flip, learned before it matters.
    def show(pending=None):
        placed = {cell for ship in fleet for cell in ship}
        paint(fd, lambda cell: FLASH if cell == pending
              else colour(SHIP if cell in placed else WATER, mine=True))

    show()
    for length, name in FLEET:
        while True:
            print(f"  {name} ({length}): press its two ends")
            bow, key, was = next_event(fd, was, keys=("r",))
            if key:
                raise Restart
            show(pending=bow)
            stern, key, was = next_event(fd, was, keys=("r",))
            if key:
                raise Restart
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
                paint(fd, lambda cell: FLASH if cell in (bow, stern)
                      else colour(WATER, mine=True))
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
            print("  press a ship's two ends to place it     r  place them again")
            print("  press a cell to fire                    space  flip boards")
            print("  washed out is YOUR ocean, vivid is THEIRS      q  quit")
            mine = place_fleet(fd)
            theirs = random_fleet(rng)

            my_shots, my_hits, my_sunk = set(), set(), set()
            # their_sunk is not drawn -- a sunk ship of yours is simply all
            # amber -- but the computer is told when a ship goes down, and stops
            # probing around the wreck, exactly as an opponent would.
            their_shots, their_hits, their_sunk = set(), set(), set()
            was, showing_mine = set(), False

            def draw(mine_board=None, flash=None):
                """Whichever board is up -- or a named one, for their turn."""
                if mine_board if mine_board is not None else showing_mine:
                    render_mine(fd, mine, their_shots, their_hits, flash)
                else:
                    render_theirs(fd, my_shots, my_hits, my_sunk)

            print("\nfleet placed. The board is THEIR ocean now -- fire away.")
            draw()

            while True:
                cell, key, was = next_event(fd, was, keys=(" ",))
                if key == " ":
                    showing_mine = not showing_mine
                    print("  showing your ocean" if showing_mine
                          else "  showing their ocean")
                    draw()
                    continue
                if showing_mine:
                    # The two grids share one keypad. Firing from here would
                    # mean shooting at coordinates you cannot see.
                    print("  that is your own ocean -- space to go back and fire")
                    continue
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
                draw()
                if all_sunk(theirs, my_hits):
                    print(f"\nyou win -- their fleet gone in {len(my_shots)} shots")
                    sweep(fd, colour(SHIP))
                    break

                # Their turn. The board flips to your ocean, the shot blinks on
                # it, and then it goes back to whichever board you were on.
                target = next_target(their_shots, their_hits - their_sunk, rng)
                their_shots.add(target)
                struck = ship_at(mine, target)
                if struck is None:
                    print("  they miss")
                else:
                    their_hits.add(target)
                    name = NAMES[mine.index(struck)]
                    if is_sunk(struck, their_hits):
                        their_sunk.update(struck)
                        print(f"  they sank your {name}")
                    else:
                        print(f"  they hit your {name}")
                blink(lambda flash: draw(mine_board=True, flash=flash), target)
                if all_sunk(mine, their_hits):
                    print(f"\nyour fleet is gone, after {len(their_shots)} shots")
                    sweep(fd, colour(HIT, mine=True))
                    break
                draw()

        except (Quit, KeyboardInterrupt):
            print("\nquitting")
    return 0
