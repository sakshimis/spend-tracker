# Product requirements: SMS spend tracker with plain-English answers

## Problem

Bank customers in India get a transaction SMS for every UPI payment, card spend and transfer, but nothing turns them
into a picture of where the money goes. Banks have the data but customers rarely use the bank's analytics screens.
Bank analysts want to know how customers' spending and feelings about spending are changing, without seeing
individuals.

## Users and what they need

| Role | Needs |
|---|---|
| Customer | Turn a pasted SMS into a saved, categorised transaction; add a note; ask questions in plain English and get the right number back in seconds; see a monthly dashboard. |
| Bank analyst | Ask questions about spending and mood trends across customers; a weekly summary; never see an individual. |
| Admin | Everything an analyst can do, plus the queue of low-confidence transactions to review. |

## Goals and how we measure them

| Goal | Measure | Result |
|---|---|---|
| Read SMS accurately | Field F1 on hand-checked SMS | 97.6% (fine-tuned DistilBERT) |
| Score note mood accurately | Accuracy and macro F1 on hand-checked notes | 95% / 95% |
| Right numbers in answers | Answers match SQL totals | Checked live (₹5,402.88 food total matched the database) |
| Fast enough to feel instant | Time per request | SMS reading about 0.45 s warm; answers 2-5 s |
| Private | Customers see only their own data; analysts only groups of 20+ | Enforced in tools and tested |
| Cheap to run | Cost per question | A few paise (Haiku 4.5), cached repeats free, BERT free in Lambda |

## Features

1. **Sign-up and sign-in** with roles (customer by default; analyst or admin given by the bank).
2. **Add SMS**: paste an SMS, the NER model fills in amount, merchant, date and account; the user checks and saves.
   Duplicates are refused unless saved on purpose; low-confidence readings go to the review queue.
3. **Categories**: known merchants, then keyword rules, then "Other"; new merchants are remembered.
4. **Notes with mood**: up to 280 characters; scored positive, neutral, negative or regret.
5. **Ask**: plain-English questions answered by the Bedrock agent using scoped tools; shows which tools ran.
6. **Dashboard and transactions** for customers; **trends** and a **weekly AI summary** for analysts.
7. **Review queue** for admins.

## Out of scope (for this version)

Reading SMS automatically from the phone; real bank integration; languages other than English and Hinglish in
notes; budgets editing screen; push notifications.

## Constraints

Student AWS account: Lambda and Bedrock allowed; RDS, Cognito, API Gateway and IAM changes not allowed; low budget.
Region Mumbai (ap-south-1). Course: BERT fine-tuning, a hand-checked test set, comparison with an LLM baseline,
a live Vercel demo, test-first development.

## Risks and how they are handled

| Risk | Handling |
|---|---|
| LLM gets a number wrong | Tools do all maths and return formatted values; prompt forbids calculating |
| Prompt tricks to see other users | Server-side user id; model-supplied ids dropped |
| Model or Hugging Face unavailable | Rules fall-back, marked in the response |
| Free database sleeps | Connection retries |
| Groq free-tier limits during evaluation | Throttled client; resumable generation; smaller comparison set when needed |
| Password guessing | scrypt hashes, 5-try lockout, same error for wrong email and wrong password |

## Work items

Tracked as GitHub issues in this repository (one per feature and per fix found in live testing).
