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


# IDENTITY RIDES ON THE WATER, and on nothing else. Only the two waters differ
# between the boards -- saturated blue is yours, washed blue is theirs -- and
# every other state is the same colour on both, at full saturation.
#
# An earlier scheme washed EVERY cell of your ocean to say whose it was, leaving
# hue free for state. It failed on the pad: at s=110 four hues are not tellable
# apart and the computer's misses vanished into your own water. Moving the miss
# hue right across the wheel barely helped, so it was saturation crushing hue in
# general rather than one bad pairing (issue #5). Life's saturation trick is
# real, but it needs hue to be carrying nothing else -- one hue under the wash,
# not four.
WATER, MISS, HIT, SHIP, SUNK = "water", "miss", "hit", "ship", "sunk"

MY_WATER = (170, 255, 255)       # blue, saturated
THEIR_WATER = (170, 130, 255)    # the same blue, washed out
PALETTE = {
    MISS: (0, 255, 255),         # red -- a shot that found nothing
    HIT: (0, 120, 255),          # pink -- the same red, one step on: it found a ship
    SHIP: (85, 255, 255),        # green -- an intact hull you are allowed to see
    SUNK: (210, 255, 255),       # purple -- a hull that is gone, on either board
}

# A fully unsaturated colour renders WHITE on this pad -- the quirk that cost an
# afternoon when DARK = (0, 0, 0) lit up the whole board in Lights Out. It is the
# brightest thing available, which is exactly what a splash wants, and it sits
# outside the palette so it can never be read as a state.
FLASH = (0, 0, 0)

BLINK_S = 0.25               # slow enough to read as blinking, not flickering
SPLASH_S = 1.2               # their shot landing on you
SHOT_S = 0.6                 # your own result: shorter, you are waiting to fire again
SETTLE_S = 0.4
SWEEP_S = 0.05

NAMES = [name for _, name in FLEET]


def colour(state, mine=False):
    """The HSV for a cell. Only WATER cares whose ocean it is on."""
    if state == WATER:
        return MY_WATER if mine else THEIR_WATER
    return PALETTE[state]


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


def render_theirs(fd, shots, hits, sunk, revealed=(), flash=()):
    """Their ocean: what you have learned by shooting at it.

    An intact enemy ship is drawn as open water, because that is the game.
    `revealed` is the exception, and it comes at the end: the hulls you never
    found, shown in the green that means an intact ship everywhere else.
    """
    def state_of(cell):
        if cell in sunk:
            return SUNK
        if cell in hits:
            return HIT
        if cell in revealed:
            return SHIP
        return MISS if cell in shots else WATER
    paint(fd, lambda cell: FLASH if cell in flash else colour(state_of(cell)))


def render_mine(fd, fleet, shots, hits, sunk, flash=()):
    """Your ocean: your fleet, and what they have managed to do to it."""
    placed = {cell for ship in fleet for cell in ship}

    def state_of(cell):
        if cell in sunk:
            return SUNK
        if cell in hits:
            return HIT
        if cell in placed:
            return SHIP
        return MISS if cell in shots else WATER
    paint(fd, lambda cell: FLASH if cell in flash
          else colour(state_of(cell), mine=True))


def blink(render, cells, seconds=SPLASH_S, settle=SETTLE_S):
    """Hold a board with some cells blinking, then leave it steady.

    Brightness is the one channel the firmware takes away, so a result cannot be
    made to stand out by being brighter. Time is still ours, and a blink on an
    otherwise still board is unmissable.

    Takes a SET of cells, not one, because the shot that sinks a ship should
    show you the whole hull rather than the single square you happened to hit.
    """
    cells = tuple(cells)
    end = time.monotonic() + seconds
    lit = True
    while time.monotonic() < end:
        render(flash=cells if lit else ())
        lit = not lit
        time.sleep(BLINK_S)
    render(flash=())
    if settle:
        time.sleep(settle)       # let the settled board be seen before it flips


def sweep(fd, filled):
    """Fill the board a row at a time -- the end of a game, either way."""
    background = colour(WATER)
    for row in range(SIDE):
        write_colours(fd, [filled if i // SIDE <= row else background
                           for i in range(CELLS)])
        time.sleep(SWEEP_S)
    time.sleep(SETTLE_S)


def reveal(fd, theirs, shots, hits, sunk, seconds=5.0):
    """Their whole fleet, once a game is over.

    Only worth doing when you lose. Win and every enemy hull is already sunk and
    purple -- the board has revealed itself. Lose and this is the only time you
    get to see the ships you never found, in the green that means an intact hull
    on your own ocean all game.
    """
    unfound = {cell for ship in theirs for cell in ship} - hits
    render_theirs(fd, shots, hits, sunk, revealed=unfound)
    time.sleep(seconds)


def place_fleet(fd):
    """Two presses per ship: its two ends. Returns the fleet, in FLEET order."""
    while True:
        try:
            return place_fleet_once(fd)
        except Restart:
            print("\nstarting placement over")


def place_fleet_once(fd):
    # Seeded from what is down RIGHT NOW, not from nothing. A press is a key
    # that appears in the matrix having been absent, so starting with an empty
    # record turns whatever a finger is already resting on into a fresh press.
    fleet, taken, was = [], set(), read_matrix(fd)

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
            # Same seeding as placement, and this is where it actually bit: a
            # finger is usually still on the last ship's stern when placement
            # ends, and an empty record fired a shot at it before you had aimed.
            was, showing_mine = read_matrix(fd), False

            def draw(mine_board=None, flash=()):
                """Whichever board is up -- or a named one, for a result."""
                if mine_board if mine_board is not None else showing_mine:
                    render_mine(fd, mine, their_shots, their_hits, their_sunk, flash)
                else:
                    render_theirs(fd, my_shots, my_hits, my_sunk, flash=flash)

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
                # Flash your own result the way theirs is flashed at you -- the
                # whole hull when the shot sinks something, so you see what you
                # got rather than the one square you happened to hit. No settle
                # afterwards: the board already shows the result and you are
                # waiting to fire again.
                hull = ship if ship is not None and is_sunk(ship, my_hits) else (cell,)
                blink(lambda flash: draw(mine_board=False, flash=flash), hull,
                      seconds=SHOT_S, settle=0)
                if all_sunk(theirs, my_hits):
                    print(f"\nyou win -- their fleet gone in {len(my_shots)} shots")
                    sweep(fd, colour(SUNK))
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
                splash = (struck if struck is not None and is_sunk(struck, their_hits)
                          else (target,))
                blink(lambda flash: draw(mine_board=True, flash=flash), splash)
                if all_sunk(mine, their_hits):
                    print(f"\nyour fleet is gone, after {len(their_shots)} shots")
                    print("  their fleet, including the ships you never found:")
                    reveal(fd, theirs, my_shots, my_hits, my_sunk)
                    break
                draw()

        except (Quit, KeyboardInterrupt):
            print("\nquitting")
    return 0
