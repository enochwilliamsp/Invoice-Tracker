# AI: payment blocker classifier

Reads a client's reply about an unpaid invoice and returns one label: the reason payment is stuck. The backend rules decide the next step.

## Status

- [x] Labels and tie-break rule: `labels.md`
- [x] Training data: 1,571 labelled replies, 150 to 165 per label
- [x] Test data: 50 labelled replies, 5 per label, kept out of training
- [x] Model trained on Adaption (23 December 2026)
- [x] Trained and untrained models scored on the test data
- [x] Free hosted model chosen and tested
- [ ] Backend connected to the hosted model: `backend-handoff.md`

## Labels

`dispute`, `missing_po`, `missing_document`, `wrong_contact`, `pending_approval`, `payment_method_issue`, `cash_flow`, `already_paid`, `payment_scheduled`, `unclear`

If a reply gives two reasons, the label that comes first in this list wins.

## For the backend

- Add `payment_method_issue`. It is not in the original backend list.
- Connection details are in `backend-handoff.md`.
- Send the model the exact text in `prompt.txt`, with the client's reply in place of `{reply}`. All the scores below used that text.
- The model answers with the label only.

## Training setup

| Setting | Value |
|---|---|
| Base model | Qwen 3.5 4B |
| Method | LoRA (rank 16), 3 epochs |
| Platform | Adaption AutoScientist |
| Extra generated rows | None |

## Results

All three models got the same prompt and the same 50 test replies.

| Model | Correct | Accuracy |
|---|---|---|
| Untrained Qwen 3.5 4B | 48/50 | 96% |
| Our trained model | 47/50 | 94% |
| `qwen4-35b-a3b`, hosted by Adaption | 47/50 | 94% |

The three are at most one reply apart, which is too close to call on 50 replies. A clear prompt was already enough for the original model, so this test does not show a gain from training.

**What the app uses:** the hosted `qwen4-35b-a3b`, which we did not train. Our trained model needs its own GPU server, and it scored no higher, so it is included as an experiment.

Our trained model's three mistakes:

- Someone who doesn't pay the bills but names nobody else: said `unclear`, should be `wrong_contact`.
- Short of cash but promises a date: said `payment_scheduled`, should be `cash_flow`.
- Unsure whether a partner already paid: said `unclear`, labelled `already_paid`. This one is debatable.

Limits: the test set is small, with 5 replies per label.

## Files

| File | What it is |
|---|---|
| `labels.md` | Label meanings, examples and tie-break rule |
| `prompt.txt` | Instructions sent to the model with every reply |
| `training_adaption.csv` | Training data in Adaption's format |
| `test.csv` | Test replies. Do not train on these |
| `backend-handoff.md` | How the backend calls the model |
| `upload_to_adaption.py` | Uploads the training data to Adaption |

The training replies were written with AI help and then checked.

Never commit an API key to this repo.
