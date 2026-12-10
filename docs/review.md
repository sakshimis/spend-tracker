# Review of the finished system

A review of the code and the live deployment after the build: what was checked, what was found, what was fixed,
and what is left as a known limitation.

## How it was reviewed

- All 161 automated tests run against a local Postgres; the NLP runtime also tested inside the exact Lambda package
  (Python 3.12, ONNX Runtime 1.19.2) with small hand-made models.
- Live checks on AWS: real Bedrock calls through the Lambda test tool as a customer and as an analyst, answers
  compared with SQL run directly in Neon; SMS reading through the deployed BERT models.
- Browser checks of the Vercel site (sign-up, sign-in, wrong password, cross-site calls blocked except from the site).
- The two Colab notebooks dry-run end to end with Colab, Google Sheets, Groq and Hugging Face replaced by fakes.

## Findings and fixes

| # | Found | Where | Fix |
|---|---|---|---|
| 1 | Analyst answers printed £ instead of ₹ | Analyst tools returned bare numbers | ₹ `*_display` fields in every analyst tool; prompt states rupees |
| 2 | "This month vs last month" compared all of November with 9 days of December | Agent chose its own dates | Tool reports unequal lengths; prompt asks for same number of days; tool returns per-category changes on the same dates |
| 3 | "What did I regret?" gave a total but no purchases | Tool did not list them | `mood_summary` returns the five most recent regret purchases (no note text sent to the model) |
| 4 | Privacy reply offered to look up the other customer "if you are them" | Prompt wording | Prompt: say other people's data cannot be shown, without offering to look it up |
| 5 | Lambda dependency could break boto3 | pg8000 pulled python-dateutil 4 | Pinned 2.9.0.post0 |
| 6 | Parallel requests failed in local dev | One shared database connection | Lock in the dev server |
| 7 | Colab on Python 3.13 could not install the pinned ONNX Runtime | Notebook install line | Notebook installs the current version; exported models capped at IR version 9 so Lambda's 1.19 can read them |
| 8 | Rules timing shown as a percentage in the results table | Table formatter | Time columns always shown in ms |
| 9 | First request after the database slept for hours failed | Neon free tier sleeps; 10 s timeout | 20 s timeout and three connection attempts |
| 10 | Long-running evaluation stalled on Groq's daily limit | Free tier 200,000 tokens a day | Run the Groq baseline on half the test set the next day |

## Security review

- Passwords: salted scrypt; never logged or returned. Tokens: HMAC-SHA256, 12-hour expiry, signing key generated
  inside the database. Five wrong passwords lock the account for 15 minutes. Wrong email and wrong password get the
  same message.
- Roles are read from the database on every request; changing a role takes effect immediately.
- Customer data is scoped on the server; analyst data is aggregated with a minimum group of 20.
- The Function URL is public (it has to be for a website) but only the Vercel site can call it from a browser,
  and every data route needs a valid token.
- No secrets in the repository; all keys are Lambda environment variables or Colab secrets.

## Known limitations (not fixed)

- BERT sometimes keeps only part of a UPI id (e.g. "blinkit.grocery" without "@hdfcbank"); merchant is its weakest
  field (91% on the test set). More UPI-heavy training data would help.
- The browser keeps the token in local storage; a cookie set by the server would be safer against scripts injected
  into the page. Acceptable for a demo with no third-party scripts.
- No per-user limit on questions to the agent; a bank deployment needs one to cap Bedrock cost.
- The first SMS after a new Lambda instance starts takes about 7 seconds while the models download.
- Test data is synthetic; accuracy on real customers' SMS needs a pilot.
