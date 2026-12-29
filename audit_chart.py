"""Print the implemented chart or compare the reference SVG with the default chart."""

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path

from hand import HandType
from strategy import HARD_TOTALS, SOFT_TOTALS, PAIRS, UPCARD_ORDER, Action, lookup_strategy

SVG_PATH = Path(__file__).with_name("blackjack-basic-strategy-6deck-S17.svg")
SVG_ACTIONS = {
    Action.HIT: "H", Action.STAND: "S", Action.DOUBLE: "D",
    Action.DOUBLE_OR_STAND: "Ds", Action.SPLIT: "P",
    Action.SURRENDER_OR_HIT: "R",
}


def svg_cells(path=SVG_PATH):
    """Read the text cells from the reference chart using their column positions."""
    root = ET.parse(path).getroot()
    ns = "{http://www.w3.org/2000/svg}text"
    rows = {}
    for element in root.iter(ns):
        x, y = float(element.get("x")), float(element.get("y"))
        if 500 < y < 2400:
            rows.setdefault(y, []).append((x, element.text or ""))
    section = None
    ordered = sorted(rows.items())
    columns = None
    for position, (y, cells) in enumerate(ordered):
        cells.sort()
        values = [value for _, value in cells]
        if values[0] == "PLAYER HAND":
            section = ("hard" if y < 1000 else "soft" if y < 1700 else "pair")
            header_y, header = ordered[position + 1]
            header.sort()
            if header_y - y > 2 or [v for _, v in header] != [
                    "2", "3", "4", "5", "6", "7", "8", "9", "10", "A"]:
                raise ValueError(f"Unexpected dealer header at y={y}")
            columns = [x for x, _ in header]
            continue
        if section and len(values) == 11:
            if columns is None or any(abs(x - cx) > 1 for (x, _), cx
                                      in zip(cells[1:], columns)):
                raise ValueError(f"Misaligned chart row at y={y}")
            label, *actions = values
            yield section, label, actions


def compare_svg(path=SVG_PATH):
    """Return (number of cells checked, discrepancies) for the default rules."""
    checked = 0
    differences = []
    for section, label, actions in svg_cells(path):
        if section == "hard":
            totals = range(5, 9) if label == "5–8" else range(17, 22) if label == "17+" else [int(label)]
            kind = HandType.HARD
        elif section == "soft":
            totals = [11 + int(label.split(",")[1])]
            kind = HandType.SOFT
        else:
            rank = label.split(",")[0]
            totals = [11 if rank == "A" else int(rank)]
            kind = HandType.PAIR
        for total in totals:
            for up, printed in zip(UPCARD_ORDER, actions):
                actual = SVG_ACTIONS[lookup_strategy(kind, total, up)]
                checked += 1
                if actual != printed:
                    differences.append((section, label, up, printed, actual))
    if checked != 350:
        raise ValueError(f"Expected 350 expanded cells, found {checked}")
    return checked, differences


def print_chart(name, chart):
    print(f"\n{name}")
    print(f"{'Hand':<6} " + " ".join(f"{up:>2}" for up in UPCARD_ORDER))
    for total in sorted(chart):
        actions = chart[total]
        print(f"{total:<6} " + (" ".join(f"{a.value:>2}" for a in actions) if actions else "—"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--svg", action="store_true", help="compare SVG with default strategy")
    args = parser.parse_args()
    if args.svg:
        checked, differences = compare_svg()
        print(f"Checked {checked} expanded cells; {len(differences)} discrepancies.")
        for section, label, up, printed, actual in differences:
            print(f"{section} {label} v {up}: SVG {printed}, code {actual}")
        raise SystemExit(bool(differences))
    for name, chart in (("HARD TOTALS", HARD_TOTALS), ("SOFT TOTALS", SOFT_TOTALS), ("PAIRS", PAIRS)):
        print_chart(name, chart)


if __name__ == "__main__":
    main()
