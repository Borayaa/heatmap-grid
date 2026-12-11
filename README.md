# heatmap-grid

A pygame toy for a "closest to the average wins" number game. It shows the numbers 1 to N as a heat-map grid, then runs a live simulation of who wins and which number would win most often.

## Run

Needs Python 3 and pygame 2.

```sh
pip install pygame   # or your distro package, e.g. python-pygame
python heatmap_grid.py
```

## What it shows

- **Grid:** the numbers 1 to N (up to 400). Each x from 1 to N gives round(0.8 × x), and every result adds heat to all numbers, fading with distance (e^(−decay × distance)). Colours run from blue (cold) through green to red (hot), ranked so the whole range is used. Hover a cell to see its count and heat.
- **Markers:** white border = hottest cell, gold frame and crown = the rounded average of the participants' numbers, cyan frame = best number from the simulation. Dimmed cells are outside the shared domain.
- **Participants:** each has a number, a lock and an own min–max domain. Unlocked numbers are random inside the domain. With 10 or fewer participants they are listed in a table with their win %.
- **Simulation:** each round, unlocked participants draw new numbers and locked ones keep theirs. Whoever is closest to the rounded average wins, the participants or the hottest cell. Ties split the win, so the shares add up to 100%.
- **Best number:** the number that would win most often when played like the hottest cell (an outsider that does not count toward the average), compared with the hottest cell itself.

## Controls

| Control | Effect |
|---|---|
| Decay speed slider | How far heat spreads: left = far, right = stays local |
| Number of cells slider | Grid size, 1 to 400 |
| Participants slider | 1 to 200 participants |
| Shared domain slider | Sets every participant's min and max |
| Click a number, min or max field | Type a value. Enter or Tab confirms, Esc cancels. Typing a number locks it |
| Lock icon | Lock or unlock a participant's number |
| `R` or "Reroll unlocked" | New random numbers for unlocked participants |
| Simulation rounds field | How many rounds to run (default 10,000) |
