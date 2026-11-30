"""Score your Sous decision model on the 84 support tickets the router example held out: how often it gives
gpt-6.1-terra's answer, how well its probabilities hold (of the answers it gave at about 0.9, were about 9 in 10
right?), and how many tickets it takes on its own at its threshold.

    python score.py                      # the model that answers SOUS_MODEL's calls, against the route column
    python score.py --model <id>:c2      # one of its decision students
    python score.py --column urgent      # a yes-or-no model of whether a ticket is urgent

Trained on train.csv (make_train.py writes it), the model never saw these 84. While its server starts, Sous says so
and this waits for it, rather than let the frontier model answer in its place.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import csv
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import openai

from decide import SousError, decide, sous_client, threshold, ticket_text
from metrics import miss, print_trust

HERE = Path(__file__).parent
TICKETS = HERE.parent / "support-ticket-router" / "tickets-labeled.csv"


def label(value: Any) -> str:
    """An answer the way tickets-labeled.csv writes it: true or false for a yes or no, else the option as it is."""
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value).strip()
    return {"yes": "true", "no": "false"}.get(text.lower(), text)


def probability_of(answer: dict) -> float | None:
    """The probability a Jev-shaped answer gives the option it chose."""
    if "noul" in answer:
        return answer["noul"] if answer["noul"] >= 0.5 else 1 - answer["noul"]
    return answer["probabilities"].get(str(answer["choice"]))


def ask(client: openai.OpenAI, model: str, row: dict, cutoff: float | None) -> tuple[dict | None, float]:
    """The model's answer to one ticket (None when its reply wasn't an answer), and how long it took."""
    started = time.monotonic()
    while True:
        try:
            answer = decide(client, model, ticket_text(row["subject"], row["body"]), cutoff)
            break
        except openai.APIStatusError as exc:
            if exc.status_code != 503:
                raise
            wait = min(max(float(exc.response.headers.get("retry-after") or 30), 5), 60)
            print(f"  The model's server is starting; trying again in {wait:.0f}s.", flush=True)
            time.sleep(wait)
        except ValueError:
            answer = None
            break
    return answer, time.monotonic() - started


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a Sous decision model on the router's held-out tickets.")
    parser.add_argument("--model", default=os.environ.get("SOUS_MODEL"),
                        help="your model's id, or one of its decision students as <id>:c2 (default SOUS_MODEL)")
    parser.add_argument("--column", choices=["route", "urgent"], default="route",
                        help="the column with the right answers (default route)")
    parser.add_argument("--split", choices=["test", "train", "all"], default="test")
    parser.add_argument("--threshold", type=float, help="score at this threshold instead of the student's own")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    if not args.model:
        sys.exit("Say which Sous model to score: set SOUS_MODEL or pass --model.")

    try:
        cutoff = args.threshold if args.threshold is not None else threshold(args.model)
    except SousError as exc:
        sys.exit(str(exc))
    with open(TICKETS, newline="") as rows:
        tickets = [r for r in csv.DictReader(rows) if args.split == "all" or r["split"] == args.split]
    # x-sous-own-model: while the model's server starts, Sous answers 503 instead of passing the call to the teacher.
    client = sous_client(timeout=900, max_retries=2, default_headers={"x-sous-own-model": "1"})

    results: dict[str, tuple[dict | None, float]] = {}
    with concurrent.futures.ThreadPoolExecutor(args.workers) as pool:
        running = {pool.submit(ask, client, args.model, row, cutoff): row["id"] for row in tickets}
        for done, future in enumerate(concurrent.futures.as_completed(running), 1):
            results[running[future]] = future.result()
            if done % 10 == 0 or done == len(tickets):
                print(f"  [{done}/{len(tickets)}]", flush=True)

    right, unreadable, points = 0, 0, []
    misses: collections.Counter = collections.Counter()
    for row in tickets:
        answer = results[row["id"]][0]
        values = (answer or {}).get("values") or {}
        name = args.column if args.column in values else next(iter(values)) if len(values) == 1 else None
        if name is None:
            unreadable += 1
            continue
        got, expected = label(values[name]), row[args.column]
        right += got == expected
        if got != expected:
            misses[(expected, got)] += 1
        jev = (answer.get("answers") or {}).get(name)
        p = probability_of(jev) if jev else None
        if p is not None:
            points.append((p, got == expected))

    n = len(tickets)
    by = collections.Counter((results[row["id"]][0] or {}).get("answered_by") or "?" for row in tickets)
    print(f"\n{args.model} on {n} tickets ({args.split}), against gpt-6.1-terra's {args.column}:")
    print(f"  Same answer:         {right / n:.1%}")
    print(f"  Seconds per ticket:  {statistics.median(r[1] for r in results.values()):.1f} (median, {args.workers} at once)")
    print(f"  Answered by:         {', '.join(f'{k} {v}' for k, v in by.most_common())}")
    if unreadable:
        print(f"  Replies that weren't an answer: {unreadable}")
    for (expected, got), count in misses.most_common(5):
        print(f"  {miss(args.column, expected, got, count)}")
    print_trust(points, n - unreadable, cutoff, ", which Sous set on the tickets it held out")


if __name__ == "__main__":
    main()
