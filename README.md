# SMS Spend Tracker

A working app where customers and bank analysts **ask questions in plain English** and get answers in
real time. Every question goes to an LLM agent on **Amazon Bedrock** (Claude Haiku 4.5) that calls tools;
the tools run SQL and do every calculation, so the numbers are exact. Back end on **AWS Lambda**
(Mumbai, `ap-south-1`), front end in **React** (`frontend/`). The NLP models plug in later.

```
React app ──HTTPS──▶ API Gateway (HTTP API) + Cognito JWT authorizer
                          │  role from Cognito groups: customer / analyst / admin
                          ▼
                    Lambda: app.handler.lambda_handler
                    ├─ tools.py   extract_entities, classify_sentiment,   (rule-based now,
                    │             categorize_merchant, spend_summary,      BERT later)
                    │             sentiment_trends, spend_change, ...
                    ├─ qa.py      plain-English questions: Bedrock tool-calling agent
                    │             (customers: own data only; analysts: anonymised)
                    ├─ agent.py   tool-calling loop + weekly analyst summary ──▶ Claude Haiku 4.5
                    │             (answers cached in llm_cache)
                    └─ db.py      pg8000 ──▶ RDS PostgreSQL
```

## What is in the repo

| Path | What it is |
| --- | --- |
| `app/handler.py` | Lambda entry point: routes, role checks, error handling, console-only setup tasks |
| `app/tools.py` | Every calculation. Analyst tools only return groups of 20+ customers |
| `app/qa.py` | Plain-English Q&A: 8 customer tools (own data only), 4 analyst tools (anonymised), prompts, cache |
| `app/agent.py` | The Bedrock tool-calling loop and the weekly analyst summary |
| `frontend/` | React app: Ask, Add SMS, Transactions, Dashboard, Trends, Review queue; Cognito sign-in |
| `scripts/dev_server.py` | Runs the API on your laptop for the React app (dev sign-in, optional offline mode) |
| `app/db.py`, `app/weeks.py` | Database helper and ISO-week helpers |
| `scripts/seed_demo.py` | Made-up demo data (60 customers x 12 weeks by default) |
| `sql/` | Schema and reference data (categories, 28 merchants) |
| `infra/` | IAM policy for Bedrock, Lambda console test events |
| `tests/` | 91 pytest tests, written before the code (see `git log`) |

## API

Sign up or sign in first; every other route needs the returned token (`Authorization: Bearer <token>`).
Behind API Gateway with a Cognito authorizer, a Cognito ID token works the same way.

| Method and path | Roles | Body or query | Returns |
| --- | --- | --- | --- |
| POST `/auth/signup` | anyone | `{"email", "password"}` (8+ characters) | `{"token", "email", "role": "customer"}`; 409 if the email exists |
| POST `/auth/login` | anyone | `{"email", "password"}` | `{"token", "email", "role"}`; 401 wrong details; 429 after 5 wrong tries (15 min lock) |

| POST `/ask` | everyone | `{"question": "How much did I spend on food last month?"}` | Answer, the tool calls behind it, `cached`, `elapsed_ms` |
| POST `/sms/parse` | customer, admin | `{"sms": "..."}` | Extracted fields and category; nothing saved |
| POST `/transactions` | customer, admin | The fields from `/sms/parse`, edited by the user | `{"id", "status", "category"}`; confidence < 0.7 → `needs_review`; a duplicate → 409 unless `allow_duplicate` |
| GET `/me/transactions` | customer, admin | `?month=2026-11` | Own transactions with notes and moods |
| POST `/transactions/{id}/note` | customer, admin | `{"text": "didn't need this"}` | Sentiment and impulse/regret flag |
| GET `/me/dashboard` | customer, admin | `?month=2026-11` | Own spend by category, regret share, budgets |
| GET `/trends/spend` | analyst, admin | `?week=2026-W48` (default: last full week) | Anonymised spend by category |
| GET `/trends/sentiment` | analyst, admin | `?week=2026-W48` | Negative and regret share by category |
| POST `/insights/weekly` | analyst, admin | `{"week": "2026-W48"}` | AI summary plus the tool calls behind it |
| GET `/admin/review-queue` | admin | none | Low-confidence transactions |

Errors: 400 bad input, 401 not signed in, 403 wrong role, 404 not found, 409 duplicate, 500 internal (details only in CloudWatch).

### How a question is answered

1. The question, today's date and the tool list go to Claude with a system prompt for the caller's role.
2. Claude works out the dates and filters ("last month", "food", "Swiggy") and calls tools such as
   `spend_total`, `spend_by_category`, `compare_periods` or `mood_summary`.
3. The Lambda runs those tools as SQL. A customer's tools are bound to their own user id on the server;
   the model cannot choose whose data to read. Analyst tools only return groups of 20+ customers.
4. Claude writes a 1-3 sentence answer using the tools' exact rupee figures. The answer and the tool calls
   are cached; the cache is keyed on the user, the question, the date and the user's data, so it refreshes
   when new transactions arrive.

## Run it on your laptop

```bash
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql://...                 # any Postgres: local, Neon, Supabase or RDS
python -m scripts.seed_demo --setup --customers 60   # tables + demo data
python -m scripts.dev_server                         # real Bedrock (AWS credentials needed), or add --offline

cd frontend && npm install
cp .env.example .env.local                           # VITE_API_URL=http://localhost:8787, VITE_DEV_AUTH=true
npm run dev                                          # open http://localhost:5173
```

`--offline` replaces Bedrock with a canned stand-in (clearly labelled, no AI) so the screens can be tried
without AWS access.

## Running the tests

Tests use a real PostgreSQL so the SQL is tested too.

```bash
pip install -r requirements-dev.txt
# any empty Postgres database you can drop tables in:
export TEST_DATABASE_URL=postgresql://postgres@localhost:5433/spend_test
pytest -q            # 60 passed
```

## Build the Lambda package

```bash
./build.sh           # -> dist/spend-tracker-lambda.zip (about 450 KB)
```

Runtime **Python 3.12**, architecture **x86_64**, handler **`app.handler.lambda_handler`**.
`python-dateutil` is pinned below 3 because the package is loaded before the runtime's boto3.

## Deploy on AWS (console, region Asia Pacific (Mumbai) ap-south-1)

1. **Budget**: Billing → Budgets → monthly cost budget of $5 with email alerts.
2. **Bedrock**: Bedrock → Model catalog → Claude Haiku 4.5 → open in playground; submit Anthropic's
   use-case form if asked. The code calls `in.anthropic.claude-haiku-4-5-20251001-v1:0` (India profile).
3. **Database**: RDS → Create database → PostgreSQL, Free tier/Sandbox template, `db.t4g.micro`,
   20 GB, Single-AZ, initial database `spendtracker`, Public access **Yes** (Lambda runs outside a VPC,
   so no NAT Gateway is needed). Security group: allow inbound 5432. Use a long random password.
4. **Lambda role**: IAM → Roles → Create role → Lambda → attach `AWSLambdaBasicExecutionRole`,
   then add `infra/lambda-bedrock-policy.json` as an inline policy (replace `ACCOUNT_ID`).
5. **Lambda function**: Create function `spend-tracker-api`, Python 3.12, x86_64, the role above.
   Upload `dist/spend-tracker-lambda.zip`. Runtime settings → handler `app.handler.lambda_handler`.
   Configuration → General: timeout 60 s, memory 512 MB. Environment variables:
   `DATABASE_URL` (with `?sslmode=require`), `BEDROCK_MODEL_ID`, `MIN_GROUP=20`.
6. **Load data**: Test tab → run the events in `infra/test-events.json` in order: `setup`, `seed`, `summary`.
   The summary event calls Bedrock for real; check its numbers against `/trends/spend`.
7. **Web address and login (what this project uses)**: our account cannot use Cognito or API Gateway, so:
   Lambda → Configuration → Function URL → Create, auth type **NONE**, CORS on, allowed origin = your
   Vercel address, allowed headers `content-type, authorization`, methods `GET, POST`. The Lambda signs
   users in itself (salted scrypt password hashes, HMAC-signed tokens valid 12 hours, a 15-minute lock
   after 5 wrong passwords; the signing key is generated and kept in the database). Everyone signs up on
   the website as a customer; give other roles from the Test tab:
   `{"admin_task": "set_role", "email": "...", "role": "analyst"}`. Give the demo customer its history with
   `{"admin_task": "attach", "email": "..."}`. Then skip to step 10 and set only `VITE_API_URL`
   (the Function URL) and `VITE_DEV_AUTH=false`.

   *Alternative with Cognito and API Gateway (steps 7 to 9):*
   **Cognito**: create a user pool (email sign-in) with an app client (no secret), groups `analyst` and
   `admin` (no group = customer), and three demo users. Add the analyst and admin users to their groups.
8. **API Gateway**: create an HTTP API with the Lambda integration and all ten routes above.
   Add a JWT authorizer (issuer `https://cognito-idp.ap-south-1.amazonaws.com/<pool-id>`, audience = app
   client id) to every route. Enable CORS for your Vercel domain.
9. **Demo history**: run the `attach` test event with the demo customer's Cognito `sub`.
10. **Front end on Vercel**: import the repo, set the root directory to `frontend`, and add
    `VITE_API_URL` (API Gateway URL), `VITE_COGNITO_USER_POOL_ID`, `VITE_COGNITO_CLIENT_ID`, `VITE_DEV_AUTH=false`.
    Add the route `POST /ask` and `GET /me/transactions` in API Gateway as well.

## Swapping in the BERT models (NLP phase)

`extract_entities(sms)` and `classify_sentiment(text)` in `app/tools.py` keep the same inputs and
outputs. Replace their bodies with onnxruntime calls to the fine-tuned DistilBERT models; the tests in
`tests/test_tools.py` say what they must still return.

## Cost and teardown

Lambda, API Gateway and Cognito are effectively free at demo volume; Bedrock is paid per call and
each weekly summary is paid for once (cache). RDS is the only item billed while idle: stop it between
sessions and delete it after grading, together with the Cognito pool, API and function.
