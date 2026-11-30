"""How a decision model did on labeled tickets: how often it was right, how well its probabilities held, and how many
tickets it could take on its own within an error budget. The calibration error and the budget work the way Sous
measures its decision students, so these line up with what the model's page says.

Each answer is a point: the probability the model gave its answer, and whether the answer was right.
"""

from __future__ import annotations

# The most an app wants wrong among the answers it acts on without a person.
BUDGET = 0.05
# The calibration table's rows, by the lowest probability in each, from the surest answers down.
LEVELS = (0.99, 0.95, 0.9, 0.8, 0.5, 0.0)


def ece(points: list[tuple[float, bool]], bins: int = 10) -> float | None:
    """Expected calibration error: how far the answers' accuracy is from the probability given them, in `bins` equal
    bins of probability, weighted by how many answers fall in each. 0 is perfect."""
    if not points:
        return None
    totals = [[0, 0.0, 0] for _ in range(bins)]
    for p, right in points:
        b = min(bins - 1, int(p * bins))
        totals[b][0] += 1
        totals[b][1] += p
        totals[b][2] += int(right)
    n = len(points)
    return round(sum(abs(c / count - s / count) * count / n for count, s, c in totals if count), 4)


def automation(points: list[tuple[float, bool]], budget: float = BUDGET) -> dict:
    """The most answers the model could give on its own with at most `budget` of them wrong: every answer at or above
    the lowest probability (`threshold`) at which that still holds. Answers at the same probability, to four places,
    go together, since an app can't tell them apart."""
    ranked = sorted(((round(p, 4), right) for p, right in points), key=lambda x: -x[0])
    best, wrong, threshold, i = 0, 0, None, 0
    while i < len(ranked):
        j = i
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            wrong += not ranked[j][1]
            j += 1
        if wrong <= budget * j:
            best, threshold = j, ranked[i][0]
        i = j
    return {"budget": budget, "threshold": threshold, "answers": best,
            "share": round(best / len(ranked), 4) if ranked else 0.0}


def at(points: list[tuple[float, bool]], threshold: float) -> dict:
    """The answers at or above `threshold`: how many, their share of every answer, and how many of them were wrong."""
    sure = [right for p, right in points if round(p, 4) >= threshold]
    return {"answers": len(sure), "share": len(sure) / len(points) if points else 0.0, "wrong": sure.count(False)}


def table(points: list[tuple[float, bool]]) -> list[dict]:
    """The answers by how sure the model was, from the surest down: how many, the probability it gave them on
    average, and how often they were right."""
    rows, high = [], None
    for low in LEVELS:
        group = [(p, right) for p, right in points if p >= low and (high is None or p < high)]
        label = f"{low:.2f} or more" if high is None else f"under {high:.2f}" if low == 0 else f"{low:.2f} to {high:.2f}"
        if group:
            rows.append({"label": label, "answers": len(group), "said": sum(p for p, _ in group) / len(group),
                         "right": sum(right for _, right in group) / len(group)})
        high = low
    return rows


def miss(column: str, expected: str, got: str, count: int) -> str:
    """One kind of wrong answer, in words."""
    if column == "urgent":
        tickets = f"{count} ticket{'s' if count > 1 else ''}"
        return f"{tickets} flagged urgent that weren't" if got == "true" else f"{tickets} not flagged that were urgent"
    return f"{count} {expected} ticket{'s' if count > 1 else ''} answered {got}"


def print_trust(points: list[tuple[float, bool]], total: int, threshold: float | None = None,
                threshold_from: str = "") -> None:
    """Print how far the model's probabilities held, and how many of `total` tickets it could take on its own."""
    if not points:
        print("\nIt gave no probabilities, so there's nothing to check them against.")
        return
    if len(points) < total:
        print(f"\n{total - len(points)} of its answers came without a probability, and aren't counted below.")
    print("\nHow sure it was, and how often it was right:")
    print(f"  {'Probability':<14}{'Answers':>8}{'It said':>10}{'Right':>9}")
    for row in table(points):
        print(f"  {row['label']:<14}{row['answers']:>8}{row['said']:>10.3f}{row['right']:>9.1%}")
    print(f"  Calibration error: {ece(points):.3f} (0 is perfect)")

    if threshold is not None:
        sure = at(points, threshold)
        print(f"\nAt its threshold, {threshold}{threshold_from}:")
        print(f"  On its own:  {sure['answers']} of {len(points)} ({sure['share']:.0%}), "
              f"{sure['wrong']} of them wrong ({sure['wrong'] / max(sure['answers'], 1):.1%})")
        print(f"  To review:   {len(points) - sure['answers']}")
    fit = automation(points)
    if fit["threshold"] is None:
        print(f"\nOn these tickets, no threshold keeps its own answers {fit['budget']:.0%} wrong or less.")
    else:
        print(f"\nFit on these same tickets, which flatters it a little: at {fit['threshold']} it takes "
              f"{fit['answers']} of {len(points)} ({fit['share']:.0%}) on its own, {fit['budget']:.0%} wrong or less.")
