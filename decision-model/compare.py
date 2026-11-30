"""Ask Jev or Laya the same question about the same 84 held-out tickets, and score their answers the way score.py
scores your Sous model: how often they give gpt-6.1-terra's answer, how well their probabilities hold, and how many
tickets they could take on their own, at most 5% wrong.

    pip install typesafe-sdk && export TYPESAFE_API_KEY=...   # Jev, TypeSafe AI's hosted model
    python compare.py jev
    pip install laya                                          # Laya, Convai Innovations' open model, on your machine
    python compare.py laya
    python compare.py jev --column urgent

Neither has seen these tickets or their labels. Each gets the question in words, with what each answer means, the
way you'd ask a model you haven't trained. Your Sous model learned from 336 labeled tickets, so this compares a
general decision model with one trained for the job.

Jev's answers are only scored here. What else you may do with them, such as train a model on them, is up to
TypeSafe's terms.
"""

from __future__ import annotations

import argparse
import collections
import csv
import statistics
import sys
import time
from pathlib import Path
from typing import Any, Callable

from metrics import miss, print_trust

HERE = Path(__file__).parent
TICKETS = HERE.parent / "support-ticket-router" / "tickets-labeled.csv"

# The two questions, as both Jev and Laya take them: a choice of one queue, and a yes or no.
QUESTIONS = {
    "route": {
        "type": "choice",
        "instructions": "Which queue should handle this support ticket for Ledgerly, an invoicing app?",
        "criteria": {
            "billing": "Ledgerly's own charges: double charges, refunds, Ledgerly's receipts and invoices to the "
                       "customer, plans, seats, cancelling, and payment methods",
            "bug": "Something in Ledgerly is broken or wrong: errors, crashes, outages, failed syncs, wrong totals, "
                   "emails or invoices that went out wrong or not at all",
            "feature_request": "Asks for something Ledgerly doesn't do yet",
            "account": "Logging in, passwords, two-factor codes, teammates and access, ownership, and the account "
                       "itself",
            "other": "Anything else, such as partnerships, pricing questions, data residency, press or jobs",
        },
    },
    "urgent": {
        "type": "noul",
        "instructions": "Is this ticket about a security problem (a hacked account, leaked data or credentials, "
                        "phishing) or an outage that stops customers from working or paying?",
    },
}


def jev(column: str) -> Callable[[dict], Any]:
    """Ask Jev, through TypeSafe's SDK. TYPESAFE_API_KEY from the environment."""
    from typesafe_sdk import Choice, Noul, TypeSafeClient

    q = QUESTIONS[column]
    question = (Choice(instructions=q["instructions"], criteria=q["criteria"]) if q["type"] == "choice"
                else Noul(instructions=q["instructions"]))
    client = TypeSafeClient()
    return lambda state: client.system_one(state=state, questions={column: question}).answers[column]


def laya(column: str) -> Callable[[dict], Any]:
    """Ask Laya, which downloads its checkpoint the first time and runs here."""
    from laya import Router

    router = Router()
    return lambda state: router.predict(state, {column: QUESTIONS[column]})["answers"][column]


def read(answer: Any) -> tuple[str, float | None]:
    """An answer, from Jev's SDK or Laya, as tickets-labeled.csv writes it, and the probability given it, if any."""
    get = answer.get if isinstance(answer, dict) else lambda key: getattr(answer, key, None)
    noul = get("noul")
    if noul is not None:
        yes = float(noul) >= 0.5
        return ("true" if yes else "false"), (float(noul) if yes else 1 - float(noul))
    choice = str(get("choice"))
    p = (get("probabilities") or {}).get(choice)
    return choice, (float(p) if p is not None else None)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score Jev or Laya on the router's held-out tickets.")
    parser.add_argument("model", choices=["jev", "laya"])
    parser.add_argument("--column", choices=list(QUESTIONS), default="route",
                        help="the question, and the column with the right answers (default route)")
    parser.add_argument("--split", choices=["test", "train", "all"], default="test")
    args = parser.parse_args()
    try:
        ask = {"jev": jev, "laya": laya}[args.model](args.column)
    except ImportError:
        sys.exit("Install its package first: pip install " + {"jev": "typesafe-sdk", "laya": "laya"}[args.model])

    with open(TICKETS, newline="") as rows:
        tickets = [r for r in csv.DictReader(rows) if args.split == "all" or r["split"] == args.split]
    right, points, seconds = 0, [], []
    misses: collections.Counter = collections.Counter()
    for done, row in enumerate(tickets, 1):
        started = time.monotonic()
        got, p = read(ask({"subject": row["subject"], "body": row["body"]}))
        seconds.append(time.monotonic() - started)
        expected = row[args.column]
        right += got == expected
        if got != expected:
            misses[(expected, got)] += 1
        if p is not None:
            points.append((p, got == expected))
        if done % 10 == 0 or done == len(tickets):
            print(f"  [{done}/{len(tickets)}]", flush=True)

    n = len(tickets)
    print(f"\n{args.model} on {n} tickets ({args.split}), against gpt-6.1-terra's {args.column}:")
    print(f"  Same answer:         {right / n:.1%}")
    print(f"  Seconds per ticket:  {statistics.median(seconds):.2f} (median, one at a time)")
    for (expected, got), count in misses.most_common(5):
        print(f"  {miss(args.column, expected, got, count)}")
    print_trust(points, n)


if __name__ == "__main__":
    main()
