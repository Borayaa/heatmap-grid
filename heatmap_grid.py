import math
import random
import sys
import time
from collections import Counter

import pygame


def get_counts(num_cells):
    """How often each number is produced by f(x) = round(0.8x) for x in 1..num_cells.
    Integer math avoids float rounding issues (4x/5 never lands exactly on .5)."""
    return Counter((4 * x + 2) // 5 for x in range(1, num_cells + 1))


MARGIN = 20
GRID_W = 600  # the grid area is always GRID_W x GRID_W; cells shrink as N grows
BAR_H = 40
PANEL_W = 470  # right-hand panel: reroll, participant table, simulation, best number
PANEL_X = GRID_W + 2 * MARGIN
WIDTH = PANEL_X + PANEL_W + MARGIN
BAR_Y = MARGIN + GRID_W + 30
SLIDER_Y = BAR_Y + BAR_H + 70
SLIDER_GAP = 60
HEIGHT = SLIDER_Y + 3 * SLIDER_GAP + 40

# Decay rate: each appearance of n spreads to number m with weight exp(-rate * |m - n|),
# so 79 and 81 get more from 80 than 78 and 82 do. Higher rate = faster decay.
RATE_MIN, RATE_MAX = 0.02, 1.0
CELLS_MIN, CELLS_MAX = 1, 400
PARTICIPANTS_MAX = 200
SIM_MAX_DIGITS = 7
LIST_MAX = 10  # participant numbers are listed/editable at this many or fewer

# Participant table columns: (x offset inside the panel, width)
COL_NUM, COL_LOCK, COL_MIN, COL_MAX, COL_BAR = (36, 56), (98, 30), (134, 56), (198, 56), (268, 130)

# Anchors: deep blue -> green (middle) -> bright red
STOPS = [(0, 0, 139), (0, 200, 0), (255, 30, 0)]


def heat(t):
    t = max(0.0, min(1.0, t))
    pos = t * (len(STOPS) - 1)
    seg = min(int(pos), len(STOPS) - 2)
    u = pos - seg
    a, b = STOPS[seg], STOPS[seg + 1]
    return tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))


def draw_crown(screen, rect):
    """Gold crown sitting in the top part of a cell."""
    w = max(6, int(rect.width * 0.7))
    h = max(5, int(rect.height * 0.4))
    x = rect.centerx - w // 2
    y = rect.top + max(1, int(rect.height * 0.06))
    pts = [(0, 1), (0, 0.3), (0.25, 0.6), (0.5, 0), (0.75, 0.6), (1, 0.3), (1, 1)]
    poly = [(x + px * w, y + py * h) for px, py in pts]
    pygame.draw.polygon(screen, (255, 215, 0), poly)
    pygame.draw.polygon(screen, (90, 60, 0), poly, max(1, w // 20))
    for px, py in ((0, 0.3), (0.5, 0), (1, 0.3)):  # jewels on the tips
        pygame.draw.circle(screen, (255, 255, 255), (int(x + px * w), int(y + py * h)), max(1, w // 12))


def compute_field(rate, num_cells, counts):
    """Heat per number m in 1..num_cells: sum over every appearance of n
    (counts[n] times) of exp(-rate*|m-n|)."""
    field = [0.0] * num_cells
    for n, cnt in counts.items():
        for m in range(1, num_cells + 1):
            field[m - 1] += cnt * math.exp(-rate * abs(m - n))
    # Percentile rank onto 0..1: the raw field is a flat plateau with a small ripple,
    # so a linear min-max stretch pins most cells at the top colour. Ranking spreads
    # the cells evenly across the whole blue-green-red range. Ties share a rank.
    vals = [round(v, 9) for v in field]
    order = sorted(set(vals))
    below, rank = 0, {}
    total = len(vals)
    for u in order:
        n = vals.count(u)
        rank[u] = (below + (n - 1) / 2) / max(total - 1, 1)
        below += n
    return [rank[v] for v in vals]


class Slider:
    def __init__(self, y, lo, hi, value, integer=False):
        self.rect = pygame.Rect(MARGIN, y, GRID_W, 8)
        self.lo, self.hi, self.value, self.integer = lo, hi, value, integer
        self.dragging = False

    def value_from_x(self, x):
        t = (min(max(x, self.rect.left), self.rect.right) - self.rect.left) / self.rect.width
        v = self.lo + t * (self.hi - self.lo)
        return round(v) if self.integer else v

    def handle(self, e):
        """Returns True when the value changed."""
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            if self.rect.inflate(20, 30).collidepoint(e.pos):
                self.dragging = True
        elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            self.dragging = False
        if self.dragging and e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
            new = self.value_from_x(e.pos[0])
            if new != self.value:
                self.value = new
                return True
        return False

    def draw(self, screen, font, label):
        screen.blit(font.render(label, True, (230, 230, 230)), (MARGIN, self.rect.y - 28))
        pygame.draw.rect(screen, (90, 90, 90), self.rect, border_radius=4)
        t = (self.value - self.lo) / ((self.hi - self.lo) or 1)
        knob_x = self.rect.left + t * self.rect.width
        pygame.draw.circle(screen, (255, 255, 255), (int(knob_x), self.rect.centery), 11)


class RangeSlider:
    """Two knobs on one track: the lower sets the domain's min, the upper its max."""

    def __init__(self, y, lo, hi, vmin, vmax):
        self.rect = pygame.Rect(MARGIN, y, GRID_W, 8)
        self.lo, self.hi, self.vmin, self.vmax = lo, hi, vmin, vmax
        self.active = None  # "min" or "max" while dragging

    def x_of(self, v):
        return self.rect.left + (v - self.lo) / ((self.hi - self.lo) or 1) * self.rect.width

    def value_from_x(self, x):
        t = (min(max(x, self.rect.left), self.rect.right) - self.rect.left) / self.rect.width
        return round(self.lo + t * (self.hi - self.lo))

    def handle(self, e):
        """Returns True when min or max changed."""
        if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
            if self.rect.inflate(20, 30).collidepoint(e.pos):
                dmin = abs(e.pos[0] - self.x_of(self.vmin))
                dmax = abs(e.pos[0] - self.x_of(self.vmax))
                # nearest knob wins; on a tie pick the side the click is on
                self.active = "min" if (dmin < dmax or (dmin == dmax and e.pos[0] < self.x_of(self.vmin))) else "max"
        elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
            self.active = None
        if self.active and e.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
            v = self.value_from_x(e.pos[0])
            if self.active == "min":
                v = min(v, self.vmax)
                if v != self.vmin:
                    self.vmin = v
                    return True
            else:
                v = max(v, self.vmin)
                if v != self.vmax:
                    self.vmax = v
                    return True
        return False

    def draw(self, screen, font, label):
        screen.blit(font.render(label, True, (230, 230, 230)), (MARGIN, self.rect.y - 28))
        pygame.draw.rect(screen, (90, 90, 90), self.rect, border_radius=4)
        x0, x1 = int(self.x_of(self.vmin)), int(self.x_of(self.vmax))
        pygame.draw.rect(screen, (120, 160, 255), (x0, self.rect.y, max(x1 - x0, 1), self.rect.height), border_radius=4)
        for x in (x0, x1):
            pygame.draw.circle(screen, (255, 255, 255), (x, self.rect.centery), 11)


def mix(c, d, t):
    return tuple(int(c[i] + (d[i] - c[i]) * t) for i in range(3))


def button(screen, font, rect, label, hot=False):
    pygame.draw.rect(screen, (70, 90, 130) if hot else (55, 55, 60), rect, border_radius=6)
    pygame.draw.rect(screen, (150, 150, 160), rect, 1, border_radius=6)
    t = font.render(label, True, (240, 240, 240))
    screen.blit(t, t.get_rect(center=rect.center))


def hottest_cell(field):
    """The cell with the highest heat. If several tie, take the one in the middle of
    them (the median by number; with an even count, the lower of the two middle ones)."""
    top = max(field)
    tied = [i + 1 for i, v in enumerate(field) if v == top]
    return tied[(len(tied) - 1) // 2]


def draw_lock(screen, rect, locked):
    col = (255, 215, 0) if locked else (130, 130, 140)
    body = pygame.Rect(0, 0, 16, 11)
    body.center = (rect.centerx, rect.centery + 4)
    pygame.draw.rect(screen, col, body, border_radius=2)
    sx = rect.centerx - 5
    if locked:  # closed shackle
        pygame.draw.lines(screen, col, False, [(sx, body.top), (sx, body.top - 6), (sx + 10, body.top - 6), (sx + 10, body.top)], 2)
    else:  # shackle swung open
        pygame.draw.lines(screen, col, False, [(sx + 10, body.top), (sx + 10, body.top - 6), (sx, body.top - 6), (sx, body.top - 3)], 2)


def percent_bar(screen, font, x, y, pct, col):
    pygame.draw.rect(screen, (50, 50, 58), (x, y + 6, COL_BAR[1], 16), border_radius=3)
    pygame.draw.rect(screen, col, (x, y + 6, int(COL_BAR[1] * min(pct, 100) / 100), 16), border_radius=3)
    t = font.render(f"{pct:.1f}%", True, (255, 255, 255))
    screen.blit(t, (x + COL_BAR[1] + 6, y + 4))


def number_box(screen, font, box, shown, focus, bad):
    pygame.draw.rect(screen, (45, 45, 55) if focus else (35, 35, 40), box, border_radius=4)
    pygame.draw.rect(screen, (255, 255, 255) if focus else (110, 110, 120), box, 2 if focus else 1, border_radius=4)
    caret = "|" if focus and pygame.time.get_ticks() // 500 % 2 == 0 else ""
    t = font.render(shown + caret, True, (255, 100, 100) if bad else (255, 255, 255))
    screen.blit(t, t.get_rect(midleft=(box.x + 8, box.centery)))


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Participant heat map")
    small = pygame.font.SysFont(None, 20)
    med = pygame.font.SysFont(None, 24)
    fonts = {}

    def num_font(size):
        if size not in fonts:
            fonts[size] = pygame.font.SysFont(None, size)
        return fonts[size]

    clock = pygame.time.Clock()

    decay = Slider(SLIDER_Y, RATE_MIN, RATE_MAX, 0.25)
    cells = Slider(SLIDER_Y + SLIDER_GAP, CELLS_MIN, CELLS_MAX, 100, integer=True)
    people = Slider(SLIDER_Y + 2 * SLIDER_GAP, 1, PARTICIPANTS_MAX, 5, integer=True)
    domain = RangeSlider(SLIDER_Y + 3 * SLIDER_GAP, 1, cells.value, 1, cells.value)

    reroll_rect = pygame.Rect(PANEL_X, MARGIN, 200, 32)
    ROW_Y, ROW_H = MARGIN + 160, 34

    # Per-participant state (parallel lists, one entry per participant)
    picks = []  # current number; used as-is when locked, otherwise just a sample
    locked = []  # locked = this number is used in every simulated round
    pmin, pmax = [], []  # own domain used for the random numbers when unlocked
    field, counts, peak = [], Counter(), 1
    sim_count = 10000
    sim = {}

    editing = None  # focused number field: (kind, participant index) with kind pick/min/max/sim
    buffer = ""

    # ---- layout helpers -------------------------------------------------
    def show_list():
        return len(picks) <= LIST_MAX

    def cell_rect(i, col):
        return pygame.Rect(PANEL_X + col[0], ROW_Y + i * ROW_H, col[1], 28)

    def hot_y():
        return ROW_Y + (len(picks) if show_list() else 0) * ROW_H

    def sim_y():
        return hot_y() + ROW_H + 14

    def sim_box():
        return pygame.Rect(PANEL_X, sim_y() + 26, 200, 28)

    def opt_y():
        return sim_y() + 122

    # ---- state ----------------------------------------------------------
    def sync_people():
        """Resize the per-participant lists and keep unlocked numbers inside their domain."""
        n = people.value
        for lst in (picks, locked, pmin, pmax):
            del lst[n:]
        while len(picks) < n:
            picks.append(random.randint(domain.vmin, domain.vmax))
            locked.append(False)
            pmin.append(domain.vmin)
            pmax.append(domain.vmax)
        for i in range(n):
            pmin[i] = min(max(pmin[i], 1), cells.value)
            pmax[i] = min(max(pmax[i], pmin[i]), cells.value)
            if locked[i]:
                picks[i] = min(max(picks[i], 1), cells.value)
            elif not pmin[i] <= picks[i] <= pmax[i]:
                picks[i] = random.randint(pmin[i], pmax[i])

    def get_val(kind, i):
        return {"pick": picks, "min": pmin, "max": pmax}[kind][i] if kind != "sim" else sim_count

    def set_val(kind, i, v):
        nonlocal sim_count
        if kind == "sim":
            sim_count = max(1, v)
        elif kind == "pick":
            picks[i] = min(max(v, 1), cells.value)
            locked[i] = True  # typing a number pins it for the whole simulation
        elif kind == "min":
            pmin[i] = min(max(v, 1), cells.value)
            pmax[i] = max(pmax[i], pmin[i])
        else:
            pmax[i] = min(max(v, 1), cells.value)
            pmin[i] = min(pmin[i], pmax[i])
        refresh()

    def commit():
        nonlocal editing, buffer
        if editing and buffer:
            set_val(editing[0], editing[1], int(buffer))
        editing, buffer = None, ""

    def refresh():
        nonlocal field, counts, peak
        domain.hi = cells.value
        domain.vmax = min(domain.vmax, cells.value)
        domain.vmin = min(domain.vmin, domain.vmax)
        sync_people()
        counts = get_counts(cells.value)
        field = compute_field(decay.value, cells.value, counts)
        peak = hottest_cell(field)
        # Restart the simulation. Each round: unlocked participants draw a random number
        # from their own domain, locked ones keep theirs; the crown goes to round(average);
        # the closest of {participants, hottest cell} wins, ties split equally, so every
        # round hands out exactly 1 win and the percentages add up to 100%.
        sim.clear()
        sim.update(
            done=0, hot=0.0, shares=[0.0] * len(picks), n=len(picks), cells=cells.value, peak=peak,
            spec=[(picks[i] if locked[i] else None, pmin[i], pmax[i]) for i in range(len(picks))],
            delta=[0.0] * (cells.value + 2),  # difference array: wins of every number 1..cells as a strategy
        )

    def run_sim(budget=0.010):
        if sim["done"] >= sim_count:
            return
        t0 = time.perf_counter()
        spec, n, hi, pk, shares, delta = sim["spec"], sim["n"], sim["cells"], sim["peak"], sim["shares"], sim["delta"]
        ri = random.randint
        batch = max(1, 1500 // n)
        while sim["done"] < sim_count and time.perf_counter() - t0 < budget:
            for _ in range(min(batch, sim_count - sim["done"])):
                vals = [p if p is not None else ri(a, b) for p, a, b in spec]
                crown = min(max(int(sum(vals) / n + 0.5), 1), hi)
                dh = abs(pk - crown)
                ds = [abs(v - crown) for v in vals]
                m = min(min(ds), dh)
                w = 1.0 / (ds.count(m) + (dh == m))
                for i, d in enumerate(ds):
                    if d == m:
                        shares[i] += w
                if dh == m:
                    sim["hot"] += w
                # Best-number bookkeeping on the very same round: a number played like the
                # hottest cell (not part of the average) beats every participant when it is
                # nearer to the crown than the nearest one, and shares the win when level.
                near = min(ds)
                lo, up = max(crown - near + 1, 1), min(crown + near - 1, hi)
                if lo <= up:
                    delta[lo] += 1.0
                    delta[up + 1] -= 1.0
                level = 1.0 / (1 + ds.count(near))
                for c in {crown - near, crown + near}:
                    if 1 <= c <= hi:
                        delta[c] += level
                        delta[c + 1] -= level
                sim["done"] += 1

    def reroll():
        for i in range(len(picks)):
            if not locked[i]:
                picks[i] = random.randint(pmin[i], pmax[i])
        refresh()

    refresh()

    while True:
        for e in pygame.event.get():
            if e.type == pygame.QUIT or (
                e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE and editing is None
            ):
                pygame.quit()
                sys.exit()
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                pos = e.pos
                hit = None
                action = None
                if reroll_rect.collidepoint(pos):
                    action = ("reroll",)
                elif sim_box().collidepoint(pos):
                    hit = ("sim", 0)
                elif show_list():
                    for i in range(len(picks)):
                        for kind, col in (("pick", COL_NUM), ("min", COL_MIN), ("max", COL_MAX)):
                            if cell_rect(i, col).collidepoint(pos):
                                hit = (kind, i)
                        if cell_rect(i, COL_LOCK).collidepoint(pos):
                            action = ("lock", i)
                if action or hit != editing:
                    commit()
                if action:
                    if action[0] == "reroll":
                        reroll()
                    elif action[0] == "lock":
                        locked[action[1]] = not locked[action[1]]
                        refresh()
                elif hit and hit != editing:
                    editing, buffer = hit, str(get_val(*hit))
            elif e.type == pygame.KEYDOWN and editing is not None:
                if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
                    commit()
                elif e.key == pygame.K_ESCAPE:  # cancel: drop what was typed
                    editing, buffer = None, ""
                else:
                    if e.key == pygame.K_BACKSPACE:
                        buffer = buffer[:-1]
                    elif e.unicode.isdigit() and len(buffer) < (SIM_MAX_DIGITS if editing[0] == "sim" else len(str(cells.value))):
                        buffer += e.unicode
                    v = int(buffer) if buffer else 0
                    ok = v >= 1 if editing[0] == "sim" else 1 <= v <= cells.value
                    if editing[0] == "min":  # half-typed numbers must not drag the other end along
                        ok = ok and v <= pmax[editing[1]]
                    elif editing[0] == "max":
                        ok = ok and v >= pmin[editing[1]]
                    if ok and v != get_val(*editing):
                        set_val(editing[0], editing[1], v)  # live update while typing
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_r:
                reroll()
            changed = decay.handle(e)
            changed = cells.handle(e) or changed
            changed = people.handle(e) or changed
            if domain.handle(e):  # the shared domain slider sets every participant's own domain
                for i in range(len(picks)):
                    pmin[i], pmax[i] = domain.vmin, domain.vmax
                changed = True
            if changed:
                refresh()

        run_sim()
        # Win share of every number 1..cells when played like the hottest cell; the best is
        # the highest (ties: the middle one). The hottest cell is itself a candidate, so
        # the best number can never score below it.
        acc, scores = 0.0, []
        for c in range(1, cells.value + 1):
            acc += sim["delta"][c]
            scores.append(round(acc, 6))
        top_score = max(scores)
        tied = [c + 1 for c, v in enumerate(scores) if v == top_score]
        best_number = tied[(len(tied) - 1) // 2]

        screen.fill((20, 20, 20))
        hover = None
        mx, my = pygame.mouse.get_pos()

        # Which participants chose each number (only shown for small groups)
        owners = {}
        if show_list():
            for i, v in enumerate(picks):
                owners.setdefault(v, []).append(i + 1)

        # Square-ish grid: as many columns as ceil(sqrt(N)), cells fill GRID_W
        num = cells.value
        cols = math.ceil(math.sqrt(num))
        size = GRID_W / cols
        font = num_font(max(8, int(size * 0.45)))
        tag_font = num_font(max(10, int(size * 0.28)))
        # The crown goes to the average of the participants' numbers (sum / count); the
        # participants closest to it win. The white border marks the highest-heat cell.
        total = sum(picks)
        avg = total / len(picks)
        crown_cell = min(max(int(avg + 0.5), 1), cells.value)
        best = min(abs(v - avg) for v in picks)
        winners = [i + 1 for i, v in enumerate(picks) if abs(v - avg) - best < 1e-9]
        for n in range(1, num + 1):
            r, c = divmod(n - 1, cols)
            rect = pygame.Rect(
                MARGIN + round(c * size),
                MARGIN + round(r * size),
                round((c + 1) * size) - round(c * size),
                round((r + 1) * size) - round(r * size),
            )
            color = heat(field[n - 1])
            if not domain.vmin <= n <= domain.vmax:  # outside the shared domain
                color = mix(color, (30, 30, 30), 0.65)
            pygame.draw.rect(screen, color, rect)
            if size >= 14:
                lum = 0.299 * color[0] + 0.587 * color[1] + 0.114 * color[2]
                txt = font.render(str(n), True, (0, 0, 0) if lum > 140 else (255, 255, 255))
                screen.blit(txt, txt.get_rect(center=rect.center))
            if n in owners and size >= 28:
                tag = tag_font.render(" ".join(f"P{p}" for p in owners[n]), True, (255, 255, 255))
                pygame.draw.rect(screen, (0, 0, 0), tag.get_rect(midbottom=(rect.centerx, rect.bottom - 1)))
                screen.blit(tag, tag.get_rect(midbottom=(rect.centerx, rect.bottom - 1)))
            if n == peak:  # highest heat
                pygame.draw.rect(screen, (255, 255, 255), rect, max(2, int(size * 0.06)))
            if n == best_number and sim["done"] and size >= 14:  # best number: cyan inner frame
                pygame.draw.rect(screen, (0, 220, 255), rect.inflate(-8, -8), 2)
            if n == crown_cell:  # gold frame + crown
                pygame.draw.rect(screen, (255, 215, 0), rect, max(2, int(size * 0.06)))
                draw_crown(screen, rect)
            if rect.collidepoint(mx, my):
                hover = n

        # Gradient legend bar
        for px in range(GRID_W):
            pygame.draw.line(
                screen,
                heat(px / (GRID_W - 1)),
                (MARGIN + px, BAR_Y),
                (MARGIN + px, BAR_Y + BAR_H),
            )
        pygame.draw.rect(screen, (255, 255, 255), (MARGIN, BAR_Y, GRID_W, BAR_H), 1)
        for label, x in (("0", MARGIN), ("100", MARGIN + GRID_W)):
            s = small.render(label, True, (230, 230, 230))
            screen.blit(s, (x if x == MARGIN else x - s.get_width(), BAR_Y + BAR_H + 6))
        if hover:
            s = small.render(
                f"{hover}: appears {counts.get(hover, 0)}x, heat {field[hover - 1] * 100:.0f}/100",
                True,
                (255, 255, 255),
            )
            screen.blit(s, s.get_rect(midtop=(MARGIN + GRID_W // 2, BAR_Y + BAR_H + 6)))

        # ---- Right-hand panel ----
        done = sim["done"]
        pct = lambda share: 100 * share / done if done else 0.0

        button(screen, med, reroll_rect, "Reroll unlocked  (R)")
        for k, line in enumerate((
            f"Sum {total} / {len(picks)} = avg {avg:.2f}",
            f"crown on {crown_cell}  (white = hottest)",
            "Winner now: " + ", ".join(f"P{w}" for w in winners[:6]) + ("..." if len(winners) > 6 else ""),
        )):
            screen.blit(med.render(line, True, (255, 215, 0) if k else (230, 230, 230)), (PANEL_X, MARGIN + 44 + k * 24))

        if show_list():
            for text, col in (("number", COL_NUM), ("lock", COL_LOCK), ("domain min - max", COL_MIN), ("win %", COL_BAR)):
                screen.blit(small.render(text, True, (150, 150, 150)), (PANEL_X + col[0], ROW_Y - 20))
            for i, v in enumerate(picks):
                y = ROW_Y + i * ROW_H
                label = med.render(f"P{i + 1}", True, (255, 215, 0) if (i + 1) in winners else (255, 255, 255))
                screen.blit(label, (PANEL_X, y + 4))
                for kind, col, val in (("pick", COL_NUM, v), ("min", COL_MIN, pmin[i]), ("max", COL_MAX, pmax[i])):
                    focus = editing == (kind, i)
                    shown = buffer if focus else str(val)
                    bad = focus and shown and not 1 <= int(shown) <= cells.value
                    number_box(screen, med, cell_rect(i, col), shown, focus, bad)
                draw_lock(screen, cell_rect(i, COL_LOCK), locked[i])
                percent_bar(screen, med, PANEL_X + COL_BAR[0], y, pct(sim["shares"][i]), (120, 160, 255))
        else:
            screen.blit(small.render(f"{len(picks)} participants (table shows at {LIST_MAX} or fewer)", True, (150, 150, 150)), (PANEL_X, ROW_Y - 20))
        hy = hot_y()
        screen.blit(med.render(f"Hottest cell ({peak})", True, (255, 215, 0)), (PANEL_X, hy + 4))
        percent_bar(screen, med, PANEL_X + COL_BAR[0], hy, pct(sim["hot"]), (255, 215, 0))

        sy = sim_y()
        screen.blit(med.render("Simulation rounds (click to type)", True, (230, 230, 230)), (PANEL_X, sy))
        focus = editing == ("sim", 0)
        number_box(screen, med, sim_box(), buffer if focus else str(sim_count), focus, False)
        every = sum(sim["shares"]) + sim["hot"]
        status = "" if done >= sim_count else f"   running {100 * done // sim_count}%"
        screen.blit(med.render(f"Total {pct(every):.1f}% of {done} rounds{status}", True, (255, 215, 0)), (PANEL_X, sy + 64))
        screen.blit(small.render("every round has one winner; tied rounds are split equally", True, (150, 150, 150)), (PANEL_X, sy + 90))

        oy = opt_y()
        screen.blit(med.render("Best number (plays like the hottest cell)", True, (230, 230, 230)), (PANEL_X, oy))
        if done:
            best_pct, hot_pct = pct(top_score), pct(sim["hot"])
            screen.blit(med.render(f"{best_number}  ->  {best_pct:.1f}% win   (cyan on the grid)", True, (0, 220, 255)), (PANEL_X, oy + 26))
            screen.blit(small.render(f"hottest cell {peak}: {hot_pct:.1f}%   best is {best_pct - hot_pct:+.1f} points", True, (255, 215, 0)), (PANEL_X, oy + 52))
            order = sorted(range(len(scores)), key=lambda c: -scores[c])
            rest = [c for c in order if c + 1 != best_number][:3]
            screen.blit(small.render("next: " + ", ".join(f"{c + 1} ({pct(scores[c]):.1f}%)" for c in rest), True, (150, 150, 150)), (PANEL_X, oy + 72))

        decay.draw(
            screen,
            small,
            f"Decay speed: {decay.value:.2f}   (left = spreads far, right = stays local)",
        )
        cells.draw(screen, small, f"Number of cells: {cells.value}")
        if editing and editing[0] != "sim" and (editing[1] >= len(picks) or not show_list()):
            editing, buffer = None, ""
        people.draw(screen, small, f"Participants: {people.value}")
        domain.draw(screen, small, f"Shared domain for everyone: {domain.vmin} to {domain.vmax}  (allowed 1 to {cells.value})")

        pygame.display.flip()
        clock.tick(60)


if __name__ == "__main__":
    main()
