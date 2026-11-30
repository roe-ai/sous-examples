"""Ask your Sous decision model about a support ticket. It answers with one of its options and a probability for
every one, in the shape Jev's answers come in, and says whether to act on the answer or send the ticket to a person.

    export SOUS_API_KEY=hk_... SOUS_MODEL=<your model's id>
    python decide.py "Charged twice" "I was billed $49 twice on Monday. Can you refund one?"

A decision model answers with a single token, the letter of one of its options, and its probability for every
option comes from that token's logprobs. Sous scales them by a temperature it fitted on the tickets it held out from
training, so that of the answers it gives at about 0.9, about 9 in 10 are right. On those same tickets it found the
lowest probability at which the model's answers were wrong at most 5% of the time: its threshold. decide() acts on
answers at or above it and sends the rest to review.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

from openai import OpenAI

DEFAULT_BASE_URL = "https://api.sousml.com"


class SousError(RuntimeError):
    """Something to fix before the model can answer, said the way to fix it."""


def base_url() -> str:
    """The Sous API, from SOUS_BASE_URL."""
    return (os.environ.get("SOUS_BASE_URL") or DEFAULT_BASE_URL).rstrip("/").removesuffix("/v1") + "/v1"


def api_key() -> str:
    if not os.environ.get("SOUS_API_KEY"):
        sys.exit("Set SOUS_API_KEY to a Sous API key. Make one in Sous, under API keys.")
    return os.environ["SOUS_API_KEY"]


def sous_client(**options: Any) -> OpenAI:
    """An OpenAI client for the Sous API, from SOUS_API_KEY and SOUS_BASE_URL."""
    return OpenAI(api_key=api_key(), base_url=base_url(), **{"max_retries": 4, **options})


def sous_get(path: str) -> dict:
    """One of the Sous API's own routes, such as /tasks/<id>, as JSON."""
    request = urllib.request.Request(base_url() + path, headers={"Authorization": f"Bearer {api_key()}",
                                                                  "User-Agent": "sous-examples"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:300]
        raise SousError(f"Sous answered {exc.code} to GET {path}: {detail}") from None


def ticket_text(subject: str, body: str) -> str:
    """A ticket the way the model read tickets in training: each column on its own line as "name: value", and none
    that's empty."""
    return "\n".join(f"{name}: {value}" for name, value in (("subject", subject), ("body", body)) if value.strip())


def student(model: str) -> dict:
    """The student that answers calls to `model`: the one promoted on the model's page, or the one named after its id
    (<id>:c2). Raises SousError unless it's a decision student."""
    task_id, _, named = model.partition(":")
    task = sous_get(f"/tasks/{task_id}")
    candidates = task.get("candidates") or []
    deciders = [f'{task_id}:{c["id"]}' for c in candidates if c.get("method") == "decision" and c.get("status") == "done"]
    which = f" Its decision students: {', '.join(deciders)}." if deciders else " It has no trained decision student yet."
    candidate_id = named or task.get("promoted")
    if not candidate_id:
        raise SousError(f"No student answers {task_id}'s calls yet. Promote one on its page, or call one by name.{which}")
    found = next((c for c in candidates if c.get("id") == candidate_id), None)
    if found is None:
        raise SousError(f"{task_id} has no student {candidate_id}.{which}")
    if found.get("method") != "decision":
        raise SousError(f"{task_id}:{candidate_id} isn't a decision student, so its answers come without "
                        f"probabilities.{which}")
    return found


def threshold(model: str) -> float | None:
    """The lowest probability at which the student's answers were wrong at most 5% of the time, on the examples Sous
    held out from training it. None when Sous couldn't set one, so no answer is sure enough to act on alone."""
    return (student(model).get("calibration") or {}).get("threshold")


def as_jev(fields: dict) -> dict:
    """Each field's answer the way TypeSafe's SDK gives Jev's: for a choice, the `choice`, the `probabilities` of every
    option, and a `confidence` from 0 (every option as likely) to 1 (certain), computed as TypeSafe's System One
    adapter computes it; for a yes or no, `noul`, the probability of yes."""
    out = {}
    for name, field in fields.items():
        options = field["options"]
        if set(options) == {"true", "false"}:
            out[name] = {"noul": options["true"]}
            continue
        total = sum(options.values()) or 1.0
        n, top = len(options), max(options.values()) / total
        out[name] = {"choice": field["answer"], "probabilities": options,
                     "confidence": round((top - 1 / n) / (1 - 1 / n), 4) if n > 1 else 1.0}
    return out


def values_of(content: str) -> dict:
    """The fields' values in a reply, as any Sous model gives them: {"route": "billing"}."""
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end < start:
        raise ValueError(f"Not an answer: {content[:200]!r}")
    values = json.loads(content[start:end + 1])
    if not isinstance(values, dict):
        raise ValueError(f"Not an answer: {content[:200]!r}")
    return values


def decide(client: OpenAI, model: str, text: str, threshold: float | None) -> dict:
    """The model's answer to `text`: its fields' values, the same answers with probabilities as Jev gives them, the
    probability that the whole answer is right, and whether that's at or above `threshold` (act on it) or not (send
    it to review). A call the frontier model answered instead, when the student's reply wasn't one of its options,
    comes without probabilities, so it goes to review."""
    raw = client.chat.completions.with_raw_response.create(model=model, messages=[{"role": "user", "content": text}])
    reply = raw.parse()
    decision = (reply.to_dict().get("sous") or {}).get("decision") or {}
    probability = decision.get("confidence")
    return {
        "values": values_of(reply.choices[0].message.content or ""),
        "answers": as_jev(decision["fields"]) if decision.get("fields") else None,
        "probability": probability,
        "act": threshold is not None and probability is not None and probability >= threshold,
        "answered_by": raw.headers.get("x-sous-answered-by"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask your Sous decision model about a support ticket.")
    parser.add_argument("subject", help="the ticket's subject")
    parser.add_argument("body", nargs="?", default="", help="the ticket's body")
    parser.add_argument("--model", default=os.environ.get("SOUS_MODEL"),
                        help="your model's id, or one of its decision students as <id>:c2 (default SOUS_MODEL)")
    parser.add_argument("--threshold", type=float,
                        help="act on answers at or above this probability (default: the one Sous set for the student)")
    args = parser.parse_args()
    if not args.model:
        sys.exit("Say which Sous model to call: set SOUS_MODEL or pass --model.")

    try:
        cutoff = args.threshold if args.threshold is not None else threshold(args.model)
    except SousError as exc:
        sys.exit(str(exc))
    answer = decide(sous_client(timeout=600), args.model, ticket_text(args.subject, args.body), cutoff)
    print(json.dumps(answer, indent=2))
    if answer["probability"] is None:
        print("Send it to review: the frontier model answered, without probabilities.")
    elif cutoff is None:
        print("Send it to review: Sous set no threshold for this student, so nothing is sure enough to act on alone.")
    elif answer["act"]:
        print(f"Act on it: {answer['probability']} is at or above its threshold, {cutoff}.")
    else:
        print(f"Send it to review: {answer['probability']} is below its threshold, {cutoff}.")


if __name__ == "__main__":
    main()
