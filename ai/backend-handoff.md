# Connecting the AI model

The backend sends one client reply and gets back one label.

| Setting | Value |
|---|---|
| Address | `https://api.prod.adaptionlabs.ai/api/v1/chat/completions` |
| Format | OpenAI chat completions |
| Model name | `qwen4-35b-a3b` |
| Key | In an environment variable on the server, `ADAPTION_API_KEY`. Never in GitHub or the frontend |
| Timeout | 8 seconds, then use the keyword check |

## Request

Header: `Authorization: Bearer <key>`

```json
{
  "model": "qwen4-35b-a3b",
  "temperature": 0,
  "reasoning_effort": "none",
  "max_tokens": 300,
  "messages": [{"role": "user", "content": "<text of prompt.txt with {reply} replaced by the client's email>"}]
}
```

Keep `reasoning_effort` as `none`. That is how it was tested.

The label is in `choices[0].message.content`. Trim spaces and check that it is one of the 10 labels. If it isn't, or the call fails, use the keyword check.

## Labels

`dispute`, `missing_po`, `missing_document`, `wrong_contact`, `pending_approval`, `payment_method_issue`, `cash_flow`, `already_paid`, `payment_scheduled`, `unclear`

`payment_method_issue` is new, so it needs a next-step rule.

## What to expect

- 47 of 50 test replies correct.
- One of the 50 calls took 84 seconds. The other 49 averaged about 0.4 seconds. The timeout above matters.
- Known mistakes: short replies such as "On it!" can come back as `payment_scheduled` instead of `unclear`.
