"""Where the card and its arrow go, macOS Look Up style: centred above the
pointer with the arrow pointing down at it, below when there is no room
above, always kept on screen. Pure, so it is unit tested."""

from dataclasses import dataclass

EDGE = 8           # min distance to the screen edges
GAP_ABOVE = 8      # arrow tip to pointer: keeps the pressed word visible
GAP_BELOW = 18     # the pointer arrow itself hangs below the hot spot
ARROW_W = 24
ARROW_H = 11
CORNER = 14        # keep the arrow off the card's rounded corners


@dataclass(frozen=True)
class Placement:
    card_x: int
    card_y: int
    arrow_x: int
    arrow_y: int
    arrow_down: bool


def _clamp(value, low, high):
    return max(low, min(value, max(low, high)))


def place(pointer, card, screen):
    """pointer (x, y), card (w, h), screen (w, h) -> Placement."""
    x, y = pointer
    width, height = card
    screen_w, screen_h = screen
    card_x = _clamp(x - width // 2, EDGE, screen_w - width - EDGE)
    arrow_x = _clamp(x - ARROW_W // 2, card_x + CORNER,
                     card_x + width - CORNER - ARROW_W)
    above = y - GAP_ABOVE - ARROW_H - height
    if above >= EDGE:
        # The arrow overlaps the card by 1 px to cover its border.
        return Placement(card_x, above, arrow_x, above + height - 1, True)
    below = _clamp(y + GAP_BELOW + ARROW_H, EDGE, screen_h - height - EDGE)
    return Placement(card_x, below, arrow_x, below - ARROW_H + 1, False)
