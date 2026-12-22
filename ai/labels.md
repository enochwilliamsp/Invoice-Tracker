# Blocker Labels (AI Stage 1)

The AI reads a client's reply about an unpaid invoice and returns two things: the **blocker** (why payment is stuck) and any **details** the client mentioned. It does not choose the next step. The backend rules do that.

## 1. Labels

The table is in priority order, which is used by the tie-break rule below.

| Priority | Label | Meaning | Suggested next step |
|---|---|---|---|
| 1 | `work_dispute` | Work is missing, incomplete or wrong | Deliver or fix the work |
| 2 | `invoice_review` | Invoice is wrong, questioned or a possible duplicate | Check, explain or reissue it |
| 3 | `missing_paperwork` | A document or reference number is missing | Send or add it |
| 4 | `approval_delay` | Waiting on the client's sign-off, vendor setup or audit | Follow up with the approver |
| 5 | `payment_method_issue` | Card or portal isn't working | Offer another way to pay |
| 6 | `cash_flow` | Client lacks the money or has paused spending | Agree a date or payment plan |
| 7 | `payment_promised` | Payment is sent, scheduled or promised | Check it arrives |
| 8 | `wrong_contact` | This person doesn't handle payment | Contact the right person |
| 9 | `unclear` | No specific reason given | Ask what's holding it up |

## 2. Easily confused replies

| Reply | Correct label | Not |
|---|---|---|
| "The amount doesn't match the quote." | `invoice_review` | `work_dispute` |
| "Please add our PO number." | `missing_paperwork` | `invoice_review` |
| "The invoice has the wrong PO number." | `invoice_review` | `missing_paperwork` |
| "We need your tax form." | `missing_paperwork` | `approval_delay` |
| "Cash is tight, can I pay Friday?" | `cash_flow` | `payment_promised` |
| "Our approver is away." | `approval_delay` | `unclear` |
| "I don't handle payments, email Ama in accounts." | `wrong_contact` | `unclear` |

## 3. Tie-break rule

Each reply gets one label. If it gives two reasons, use the one with the higher priority (closest to 1).

Example: "We still need the final files, and the invoice needs the tax listed separately before we can process it." → `work_dispute`

## 4. Output format

Reply: "Our bookkeeper needs your tax form before we can add you to the payment system."

```json
{
  "blocker": "missing_paperwork",
  "contact_person": "bookkeeper",
  "document_needed": "tax form",
  "promised_date": "",
  "disputed_issue": ""
}
```

| Field | What goes in it |
|---|---|
| `blocker` | One of the 9 labels above |
| `contact_person` | A person or role the client mentions |
| `document_needed` | A document or reference the client asks for |
| `promised_date` | A date given for payment or follow-up, as written (e.g. "next Friday") |
| `disputed_issue` | The specific problem with the work or invoice |

Use only what the reply says. If a detail isn't mentioned, return `""`.

## 5. Example replies

### `work_dispute`
- I'm holding payment because the work doesn't match the specifications in our agreement.
- We still need the final files, and the invoice needs the tax listed separately before we can process it.

### `invoice_review`
- I can't approve this invoice as submitted; the amount doesn't match the quote we agreed on.
- I thought the deposit covered the full amount. Could you clarify what this remaining balance is for?
- This invoice is addressed to our old company name. Please reissue it to the correct entity.
- Looks like we paid this invoice already—could you check whether this is a duplicate?
- The amount charged in euros is higher than I expected after the exchange conversion. I'm checking it with finance.
- The invoice has the wrong PO number, and the hourly rate doesn't match what we approved.

### `missing_paperwork`
- We're unable to release payment until you add our purchase order number to the invoice.
- Our bookkeeper needs your tax form before we can add you to the payment system.

### `approval_delay`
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

### `payment_promised`
- Our accounts payable team has scheduled this invoice for the next payment run, which is on the 15th.
- Sorry, I missed this in my inbox. I'll send the payment today.
- The transfer's been sent, but our bank says it may take a few business days to clear.
- The check is in the mail; it should reach you early next week.
- I've been out sick and haven't been able to deal with the invoices. I'll take care of it when I'm back.
- This went straight to my junk folder—just found it now. I'll get it paid ASAP.

### `wrong_contact`
- I don't handle payments, please email Ama in accounts.
- Kofi has left the company. Send this to our finance team instead.

### `unclear`
- I'm still checking on it and will get back to you.
- There are a few things we need to sort out on our end first.
- We haven't forgotten about this. I should have an update for you soon.
- Let me circle back once I've had a chance to review everything.
- We're working through it; thanks for bearing with us.
