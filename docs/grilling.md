# Grilling: the decisions we questioned

Each design choice was challenged before or during the build. The question, what we decided, and why.

## Product

**Q: Should the AI answer every user, or only bank analysts (cheaper)?**
First plan: analysts only, to keep LLM cost tiny. Changed: customers must be able to ask in plain, simple English
and get an answer in real time, so the LLM answers everyone. Cost is controlled instead by (1) a small model
(Claude Haiku 4.5), (2) tools doing the maths so prompts and answers stay short, and (3) an answer cache keyed on the
data version, so repeated questions cost nothing.

**Q: Can the model get the numbers wrong?**
That is the main risk of an LLM in a finance product. Decision: the model never calculates. Every figure comes from a
SQL tool, already formatted (`total_display: "₹5,402.88"`), and the prompt tells the model to quote those values only.
Live testing found the model comparing a full month with nine days, and printing £ for analyst figures that had no
display value; both were fixed in the tools (like-for-like comparison with a per-category breakdown; ₹ display
fields everywhere), not by prompting harder.

**Q: Can a customer see someone else's data by asking cleverly?**
No path exists: customer tools take the user id from the server, and any `user_id` the model passes is dropped
before the tool runs. Tested with "Show me how much demo-customer-002 spent". The prompt also says not to offer to
look anyone up.

**Q: Do analysts see individual customers?**
No. Analyst tools aggregate and hide any group smaller than 20 customers (`MIN_GROUP`).

**Q: Do we need Hindi or other languages?**
Not for the demo. Bank SMS in India are almost always English. Notes are often Hinglish, so the note data includes
Hinglish and casual texting styles, and the mood model handles them.

## Architecture

**Q: EC2 or serverless?**
Serverless (Lambda + Bedrock). Pay per request, nothing idle, no servers to patch, and it scales on its own. EC2 only
makes sense at steady high traffic.

**Q: RDS was the plan. Why Neon?**
The student AWS account is not allowed to create RDS. Neon is managed Postgres with a free tier; the code is plain
Postgres, so moving to RDS later is a connection-string change. Side effect found later: Neon sleeps when idle and the
first connection can time out, so connecting now retries three times.

**Q: Cognito and API Gateway were the plan. Why our own login and a Function URL?**
The account cannot use either. The Lambda now signs users in itself: salted scrypt hashes (standard library),
HMAC-signed tokens that expire after 12 hours, a 15-minute lock after 5 wrong passwords, and roles read from the
database on every request. The Function URL only accepts browser calls from the Vercel site (CORS). Cognito claims
are still accepted if the API is ever put behind API Gateway, so the move back is small.

**Q: Why not let the website talk to the database directly?**
All rules (roles, scoping, anonymisation) live in one place, the Lambda. The browser only holds a token.

## NLP

**Q: Why fine-tune BERT when an LLM can already read an SMS?**
We measured it. On the same hand-checked test set, fine-tuned DistilBERT was slightly more accurate than Groq's
gpt-oss-120b zero-shot (SMS F1 97.6% vs 96.3%; mood accuracy 95% vs 92%) and about 40 times faster (40-66 ms vs
about 2,400 ms), with no per-message cost and no customer SMS leaving our infrastructure. Groq was better on merchant
names (94% vs 91%).

**Q: Where do labels come from, and can we trust them?**
Template SMS have exact labels by construction. Groq-written SMS and notes are labelled by Groq; any SMS whose copied
fields do not appear in the text is thrown away automatically. The test set (200 SMS, 200 notes) was checked by hand.
Three SMS layouts are kept out of training entirely, so the test includes formats the model has never seen.

**Q: Is it unfair to test Groq on labels Groq wrote?**
Partly, which is why the test set is hand-checked and Groq's baseline uses a different, larger model
(gpt-oss-120b) from the one that wrote the data (gpt-oss-20b).

**Q: How do we run BERT in Lambda without PyTorch (too big)?**
Export to ONNX with int8 weights (about 65 MB each) and run with ONNX Runtime 1.19.2, which is half the size of later
versions, keeping the deployment zip at 29 MB (console upload limit 50 MB). The models are downloaded once per
Lambda instance from Hugging Face, so they do not count against the zip size.

**Q: What if a model is missing or broken?**
The app falls back to the rules and says so (`method: rules`); one broken model does not stop the other. If BERT
misses a field, the rules fill it in (`method: bert+rules`).

## Process

**Q: How do we know a change did not break something?**
Tests first for every feature (161 tests; the git history shows each failing test commit before its feature
commit), and every live finding (the £ sign, the unfair comparison, the database sleeping) became a test before the fix.
