# SMS Spend Tracker: agent back end on AWS Lambda

The GenAI half of the project: a role-based API on **AWS Lambda** (Mumbai, `ap-south-1`) with an
**Analyst Insight Agent** on **Amazon Bedrock** that uses tool calling. The NLP models plug in later.

```
React app ──HTTPS──▶ API Gateway (HTTP API) + Cognito JWT authorizer
                          │  role from Cognito groups: customer / analyst / admin
                          ▼
                    Lambda: app.handler.lambda_handler
                    ├─ tools.py   extract_entities, classify_sentiment,   (rule-based now,
                    │             categorize_merchant, spend_summary,      BERT later)
                    │             sentiment_trends, spend_change, ...
                    ├─ agent.py   Bedrock Converse tool-calling loop ──▶ Claude Haiku 4.5
                    │             (analysts only, answers cached in llm_cache)
                    └─ db.py      pg8000 ──▶ RDS PostgreSQL
```

## What is in the repo

| Path | What it is |
| --- | --- |
| `app/handler.py` | Lambda entry point: routes, role checks, error handling, console-only setup tasks |
| `app/tools.py` | Every calculation. Analyst tools only return groups of 20+ customers |
| `app/agent.py` | The agent: tool specs, system prompt, tool-calling loop, cache |
| `app/db.py`, `app/weeks.py` | Database helper and ISO-week helpers |
| `scripts/seed_demo.py` | Made-up demo data (60 customers x 12 weeks by default) |
| `sql/` | Schema and reference data (categories, 28 merchants) |
| `infra/` | IAM policy for Bedrock, Lambda console test events |
| `tests/` | 60 pytest tests, written before the code (see `git log`) |

## API

All routes need a Cognito ID token (`Authorization: Bearer <token>`).

| Method and path | Roles | Body or query | Returns |
| --- | --- | --- | --- |
| POST `/sms/parse` | customer, admin | `{"sms": "..."}` | Extracted fields and category; nothing saved |
| POST `/transactions` | customer, admin | The fields from `/sms/parse`, edited by the user | `{"id", "status", "category"}`; confidence < 0.7 → `needs_review` |
| POST `/transactions/{id}/note` | customer, admin | `{"text": "didn't need this"}` | Sentiment and impulse/regret flag |
| GET `/me/dashboard` | customer, admin | `?month=2026-11` | Own spend by category, regret share, budgets |
| GET `/trends/spend` | analyst, admin | `?week=2026-W48` (default: last full week) | Anonymised spend by category |
| GET `/trends/sentiment` | analyst, admin | `?week=2026-W48` | Negative and regret share by category |
| POST `/insights/weekly` | analyst, admin | `{"week": "2026-W48"}` | AI summary plus the tool calls behind it |
| GET `/admin/review-queue` | admin | none | Low-confidence transactions |

Errors: 400 bad input, 401 not signed in, 403 wrong role, 404 not found, 500 internal (details only in CloudWatch).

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
7. **Cognito**: create a user pool (email sign-in) with an app client (no secret), groups `analyst` and
   `admin` (no group = customer), and three demo users. Add the analyst and admin users to their groups.
8. **API Gateway**: create an HTTP API with the Lambda integration and the eight routes above.
   Add a JWT authorizer (issuer `https://cognito-idp.ap-south-1.amazonaws.com/<pool-id>`, audience = app
   client id) to every route. Enable CORS for your Vercel domain.
9. **Demo history**: run the `attach` test event with the demo customer's Cognito `sub`.

## Swapping in the BERT models (NLP phase)

`extract_entities(sms)` and `classify_sentiment(text)` in `app/tools.py` keep the same inputs and
outputs. Replace their bodies with onnxruntime calls to the fine-tuned DistilBERT models; the tests in
`tests/test_tools.py` say what they must still return.

## Cost and teardown

Lambda, API Gateway and Cognito are effectively free at demo volume; Bedrock is paid per call and
each weekly summary is paid for once (cache). RDS is the only item billed while idle: stop it between
sessions and delete it after grading, together with the Cognito pool, API and function.
