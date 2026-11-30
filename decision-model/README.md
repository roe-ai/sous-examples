# Decision model

A model for one decision in your app, the kind of model TypeSafe's Jev is. It reads a support ticket, picks the queue
that should handle it from five answers, and gives a probability for every one, so your app acts on the answers it's
sure of and sends the rest to a person. It learns from the same tickets as the
[support ticket router](../support-ticket-router).

```python
from decide import decide, sous_client, threshold, ticket_text

client, model = sous_client(), "<your model's id>"  # SOUS_API_KEY from the environment
ticket = ticket_text("Charged twice", "I was billed $49 twice on Monday. Can you refund one?")
decide(client, model, ticket, threshold(model))
# Shaped like this (the numbers are for illustration):
# {"values": {"route": "billing"},
#  "answers": {"route": {"choice": "billing", "probabilities": {"billing": 0.98, "bug": 0.01, ...}, "confidence": 0.97}},
#  "probability": 0.98, "act": True, "answered_by": "c2"}
```

`answers` comes in the shape TypeSafe's SDK gives Jev's answers in: `choice`, `probabilities` and `confidence` for a
choice, and `noul`, the probability of yes, for a yes or no. Code written for Jev reads it the same way.
`probability` is how likely the whole answer is to be right, and `act` says whether that's at or above the model's
threshold.

## How it works

A decision model answers with a single token: the letter of one of its options. Its probability for every option
comes from that token's logprobs, so there's no reasoning first and no text to parse, and an answer takes a few
tokens.

Sous calibrates those probabilities on the tickets it held out from training. It fits one number, a temperature the
logprobs are divided by, so that of the answers the model gives at about 0.9, about 9 in 10 are right. On the same
tickets it sets the model's threshold: the lowest probability at which its answers were wrong at most 5% of the
time. At or above it, the model can act alone. Below it, the ticket goes to a person, or to the frontier model.

[How to train your own Jev](https://sousml.com/guides/train-your-own-jev) walks through each step.

This isn't Jev, and it doesn't learn from Jev's answers: its labels are gpt-6.1-terra's, from the router example.
Sous isn't affiliated with TypeSafe AI.

## One run

This is the decision model at [app.sousml.com/models/c22bfdc6](https://app.sousml.com/models/c22bfdc6). Sous
trained it on November 30, 2026 from `train.csv`, as step 2 below describes, and its Qwen3.5 4B decision model
(`c5`) answers its calls. Calling `c22bfdc6` takes the API key of the account that owns it.

Sous held out 67 of the 336 tickets and trained six models on the other 269: decision models on Qwen3.5 2B and 4B,
and ordinary fine-tuned models on Qwen3.5 2B, 4B and 9B and Inkling 2 Mini. On the 67 tickets none of them trained
on:

| Model | Same queue as the label | Per 1,000 calls | Time per call |
| --- | --- | --- | --- |
| **Qwen3.5 4B, decision** (`c5`), which Sous recommended | **97.0%** (65 of 67) | **$0.032** | **0.31 s** |
| Qwen3.5 2B, decision (`c2`) | 95.5% | $0.016 | 0.37 s |
| Qwen3.5 2B (`c1`) | 95.5% | $0.014 | 0.20 s |
| Qwen3.5 4B (`c3`) | 95.5% | $0.029 | 0.28 s |
| Qwen3.5 9B (`c4`) | 95.5% | $0.064 | 0.58 s |
| Inkling 2 Mini (`c6`) | 94.0% | $0.087 | 0.29 s |
| gpt-6.1-terra, asked the same question | 92.5% | $0.43 | 3.26 s |
| Always `billing` | 37.3% | | |

Sixty-seven tickets is a small test: 97.0% is 89.7% to 99.2% at 95% confidence. Before training, Qwen3.5 4B gave the
label's queue on 91.0% of them.

The 4B decision model's own probabilities held better than a fitted temperature, so Sous kept them. They're off by
2.5% on average. At 5% wrong its threshold is 0.90, and all 67 tickets were at or above it, so it could have routed
every one on its own. The 2B decision model's probabilities were off by 1.1%, with a threshold of 0.83.

Both of its misses were tickets about an invoice email that showed another customer's bank details, labeled
`billing`, which it sent to `other`. `train.csv` has four tickets like that, and their labels disagree: two are
`billing`, one `bug` and one `other`. The trainer agent suggested deciding which queue owns those reports.

Training all six cost 16.02 credits ($16.02). The 4B decision model took 2 minutes 37 seconds on one H100.

## What's here

| File | What it is |
| --- | --- |
| `make_train.py` | Writes `train.csv` to upload: the 336 tickets the router trained on, with gpt-6.1-terra's route, and only the columns the model reads |
| `decide.py` | `decide()`, `threshold()`, and a command line that asks your model about one ticket |
| `score.py` | Scores your model on the 84 tickets the router held out: how often it's right, how well its probabilities hold, and how many it takes on its own |
| `compare.py` | Asks Jev or Laya the same question about the same 84 tickets, and scores them the same way |
| `metrics.py` | The scoring, measured the way Sous measures its decision models, so it lines up with the model's page |

The tickets are in [`../support-ticket-router`](../support-ticket-router): `tickets-labeled.csv` has gpt-6.1-terra's
labels and says which 84 were held out.

## Run it

1. Install the requirements, from the top of this repo: `pip install -r requirements.txt`. Then write the file to
   train on:

   ```sh
   cd decision-model
   python make_train.py
   ```

2. Train it. In Sous, **New model**, then **A decision model**:

   - **What should it decide?** "Which queue should handle this support ticket?", with the answers `billing`, `bug`,
     `feature_request`, `account` and `other`.
   - **Show it some examples**: upload `train.csv`. The example is **All of them**, the subject and the body, and
     the answers are in `route`.
   - **Check a few answers**: they're gpt-6.1-terra's, from the file, and the model learns from them as they are.
   - **Ready to train**: Sous shows the price before anything starts. It trains decision models beside models that
     reason first, tests each on tickets it kept aside, and recommends one.

3. Ask it about a ticket. Once a decision model answers your model's calls, call it by the model's id. Before that,
   or to try another, call one by name, `<id>:c2`; the model's page says which ones are decision models.

   ```sh
   export SOUS_API_KEY=hk_... SOUS_MODEL=<the model's id>
   python decide.py "Charged twice" "I was billed \$49 twice on Monday. Can you refund one?"
   ```

   The model's server sleeps after 2 minutes without calls. The next call wakes it, which takes about 3 minutes, and
   calls in that time go to the frontier model, so they come back without probabilities and `decide()` sends them to
   review.

4. Score it on the 84 tickets it never saw:

   ```sh
   python score.py
   python score.py --model "$SOUS_MODEL:c2"
   ```

   It prints how often the model gave gpt-6.1-terra's route, a table of how sure it was against how often it was
   right, its calibration error, and how many tickets it takes on its own at its threshold.

5. Optional: ask Jev or Laya the same question about the same tickets, and score them the same way.

   ```sh
   pip install typesafe-sdk && export TYPESAFE_API_KEY=...
   python compare.py jev
   pip install laya
   python compare.py laya
   ```

   Neither has seen these tickets. Each gets the question in words, with what each answer means, the way you'd ask a
   model you haven't trained. Jev's answers are only scored here: what else you may do with them, such as train a
   model on them, is up to TypeSafe's terms.

For a yes-or-no model, ask "Is this ticket urgent?" with the answers Yes and No. `python make_train.py --column
urgent` writes `train-urgent.csv`, with the answers in `urgent`, and `--column urgent` scores it with `score.py` and
`compare.py`.
