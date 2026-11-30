"""Write the file to train the decision model on: the 336 tickets the router example trained on, with gpt-6.1-terra's
answer to one question, and only the columns the model should read.

    python make_train.py                  # train.csv: subject, body, route
    python make_train.py --column urgent  # train-urgent.csv: subject, body, urgent as Yes or No

The 84 tickets the router held out stay out, so score.py tests the model on tickets it never saw. A decision model
can read every column but its answers, so the file keeps just the ticket.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

HERE = Path(__file__).parent
TICKETS = HERE.parent / "support-ticket-router" / "tickets-labeled.csv"


def main() -> None:
    parser = argparse.ArgumentParser(description="Write the tickets to train a decision model on.")
    parser.add_argument("--column", choices=["route", "urgent"], default="route",
                        help="the column with the answers (default route)")
    args = parser.parse_args()
    with open(TICKETS, newline="") as rows:
        tickets = [r for r in csv.DictReader(rows) if r["split"] == "train"]
    out = HERE / ("train.csv" if args.column == "route" else f"train-{args.column}.csv")
    with open(out, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["subject", "body", args.column])
        writer.writeheader()
        for r in tickets:
            answer = r["route"] if args.column == "route" else "Yes" if r["urgent"] == "true" else "No"
            writer.writerow({"subject": r["subject"], "body": r["body"], args.column: answer})
    print(f"{len(tickets)} tickets in {out.name}")


if __name__ == "__main__":
    main()
