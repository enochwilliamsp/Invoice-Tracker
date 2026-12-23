# Blocker Labels (AI Stage 1)

The AI reads one client reply about an unpaid invoice and returns exactly one label: the reason payment is stuck. It does not choose the next step. The backend rules do that.

## 1. Labels

The table is in priority order, which is used by the tie-break rule below.

| Priority | Label | Use it when |
|---|---|---|
| 1 | `dispute` | They question or disagree with the bill or the work |
| 2 | `missing_po` | They need a purchase order (PO) number added or corrected |
| 3 | `missing_document` | They need the invoice again, a corrected copy, or another file |
| 4 | `wrong_contact` | This person doesn't handle payment |
| 5 | `pending_approval` | Waiting on their sign-off, vendor setup or audit |
| 6 | `payment_method_issue` | Their card, payment link or portal isn't working |
| 7 | `cash_flow` | They can't pay it all right now, or have paused spending |
| 8 | `already_paid` | They say they have paid or sent the money |
| 9 | `payment_scheduled` | They say payment is coming |
| 10 | `unclear` | They don't give a reason |

## 2. Tie-break rule

Each reply gets one label. If it gives two reasons, use the one with the higher priority (closest to 1).

Example: "The invoice has the wrong PO number, and the hourly rate doesn't match what we approved." → `dispute`

## 3. Easily confused replies

| Reply | Correct label | Not |
|---|---|---|
| "The amount doesn't match the quote." | `dispute` | `missing_document` |
| "Please add our PO number." | `missing_po` | `missing_document` |
| "We need your tax form." | `missing_document` | `pending_approval` |
| "I don't handle payments, email Ama in accounts." | `wrong_contact` | `unclear` |
| "My card was declined, I'll try again tomorrow." | `payment_method_issue` | `payment_scheduled` |
| "Cash is tight, can I pay Friday?" | `cash_flow` | `payment_scheduled` |
| "I sent the transfer yesterday." | `already_paid` | `payment_scheduled` |

## 4. Output format

Reply: "Our bookkeeper needs your tax form before we can add you to the payment system."

```json
{"label": "missing_document"}
```

The label must be spelled exactly as in section 1.

## 5. Example replies

### `dispute`
- I can't approve this invoice as submitted; the amount doesn't match the quote we agreed on.
- I'm holding payment because the work doesn't match the specifications in our agreement.
- I thought the deposit covered the full amount. Could you clarify what this remaining balance is for?
- The amount charged in euros is higher than I expected after the exchange conversion. I'm checking it with finance.
- The invoice has the wrong PO number, and the hourly rate doesn't match what we approved.

### `missing_po`
- We're unable to release payment until you add our purchase order number to the invoice.
- What's the PO number for this? Our system won't accept the invoice without one.

### `missing_document`
- This invoice is addressed to our old company name. Please reissue it to the correct entity.
- Our bookkeeper needs your tax form before we can add you to the payment system.
- We still need the final files, and the invoice needs the tax listed separately before we can process it.

### `wrong_contact`
- I don't handle payments, please email Ama in accounts.
- Kofi has left the company. Send this to our finance team instead.

### `pending_approval`
- The only person authorized to approve payments is away until Monday.
- The payment's waiting on an approver who's away, and we're also missing the budget code for this expense.
- Our vendor setup isn't complete, and we're migrating to a new payment system this month.
- We've paused vendor payments while we complete an audit, and our new finance system isn't live yet.

### `payment_method_issue`
- My card was declined when I tried to pay online. I'll try another one tomorrow.
- I can't get into the billing portal right now. Could you send me a payment link?

### `cash_flow`
- Hey, cash is a bit tight this week. Can I get you paid next Friday?
- We've paused discretionary spending until our next budget review, so this payment is on hold.
- Our client hasn't paid us yet, so we're waiting on that money before we can pay your invoice.

### `already_paid`
- Looks like we paid this invoice already—could you check whether this is a duplicate?
- The transfer's been sent, but our bank says it may take a few business days to clear.
- The check is in the mail; it should reach you early next week.

### `payment_scheduled`
- Our accounts payable team has scheduled this invoice for the next payment run, which is on the 15th.
- Sorry, I missed this in my inbox. I'll send the payment today.
- I've been out sick and haven't been able to deal with the invoices. I'll take care of it when I'm back.
- This went straight to my junk folder—just found it now. I'll get it paid ASAP.

### `unclear`
- I'm still checking on it and will get back to you.
- There are a few things we need to sort out on our end first.
- We haven't forgotten about this. I should have an update for you soon.
- Let me circle back once I've had a chance to review everything.
- We're working through it; thanks for bearing with us.
