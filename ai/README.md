# AI: payment blocker classifier

Reads a client's reply about an unpaid invoice and returns one label: the reason payment is stuck. The backend rules decide the next step.

## Status

- [x] Labels and tie-break rule: `labels.md`
- [x] Training data: 1,571 labelled replies, 150 to 165 per label
- [x] Test data: 50 labelled replies, 5 per label, kept out of training
- [x] Data uploaded to Adaption and training started (23 December 2026)
- [ ] Score the trained model against the untrained model on the test data
- [ ] Host the model so the backend can call it

## Labels

`dispute`, `missing_po`, `missing_document`, `wrong_contact`, `pending_approval`, `payment_method_issue`, `cash_flow`, `already_paid`, `payment_scheduled`, `unclear`

If a reply gives two reasons, the label that comes first in this list wins.

## For the backend

- Add `payment_method_issue`. It is not in the original backend list.
- Send the model the exact text in `prompt.txt`, with the client's reply in place of `{reply}`. The model was trained on that text.
- The model answers with the label only.

## Training setup

| Setting | Value |
|---|---|
| Base model | Qwen 3.5 4B |
| Method | LoRA (rank 16), 3 epochs |
| Platform | Adaption AutoScientist |
| Extra generated rows | None |

## Files

| File | What it is |
|---|---|
| `labels.md` | Label meanings, examples and tie-break rule |
| `prompt.txt` | Instructions sent to the model with every reply |
| `training_adaption.csv` | Training data in Adaption's format |
| `test.csv` | Test replies. Do not train on these |
| `upload_to_adaption.py` | Uploads the training data to Adaption |

The training replies were written with AI help and then checked.

Never commit an API key to this repo.
