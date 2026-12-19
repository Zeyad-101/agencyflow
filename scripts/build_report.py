"""Build simulated campaign reports from normalized CSV or JSON events."""
import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.reports import build_report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--week-start", type=date.fromisoformat, help="Monday ISO date, defaults to all")
    parser.add_argument("--output", type=Path, default=Path("."))
    args = parser.parse_args()
    if args.week_start and args.week_start.weekday():
        parser.error("week-start must be a Monday")
    with args.input.open(encoding="utf-8-sig", newline="") as source:
        events = list(csv.DictReader(source)) if args.input.suffix.lower() == ".csv" else json.load(source)
    report = build_report(events, args.week_start)
    args.output.mkdir(exist_ok=True, parents=True)
    for ext in ("csv", "html"):
        (args.output / f"report.{ext}").write_text(report[ext], encoding="utf-8", newline="")


if __name__ == "__main__":
    main()
