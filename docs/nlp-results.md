# NLP results: rules vs Groq zero-shot vs fine-tuned DistilBERT

## Data

| Set | SMS | Notes |
|---|---|---|
| Training | about 1,900 (1,500 template + Groq-written) | about 1,000 (Groq-written, English, Hinglish, casual) |
| Test, hand-checked | 200 (100 Groq-written + 100 template in 3 layouts never seen in training) | 200 (50 per label) |

Hand-check: _fill in: "I checked 200 SMS and 200 notes and changed or dropped N SMS rows and M note rows."_

## Models

DistilBERT (`distilbert-base-uncased`) fine-tuned twice on a Colab T4 GPU, 4 epochs each (about 40 seconds per
model): token classification (BIO tags for AMOUNT, MERCHANT, DATE, ACCOUNT) and sentence classification (positive,
neutral, negative, regret). Exported to ONNX with int8 weights and run with ONNX Runtime on CPU.
Published at huggingface.co/Sakshimishra12/spend-tracker-nlp.

## Full test set (rules vs BERT)

| SMS reading (200) | Rules (regex) | DistilBERT |
|---|---|---|
| Amount accuracy | 100.0% | 99.0% |
| Merchant accuracy | 48.0% | 85.5% |
| Date accuracy | 78.0% | 100.0% |
| Account accuracy | 46.0% | 100.0% |
| F1 | 74.6% | 95.9% |
| All fields correct | 21.0% | 85.0% |

| Note mood (200) | Rules (keywords) | DistilBERT |
|---|---|---|
| Accuracy | 51.5% | 96.5% |
| Macro F1 | 49.4% | 96.5% |

## All three systems (every second test item: 100 SMS, 100 notes)

| SMS reading | Rules | Groq gpt-oss-120b zero-shot | DistilBERT |
|---|---|---|---|
| Amount accuracy | 100.0% | 100.0% | 100.0% |
| Merchant accuracy | 51.0% | 94.0% | 91.0% |
| Date accuracy | 81.0% | 88.0% | 100.0% |
| Account accuracy | 50.0% | 99.0% | 100.0% |
| Precision | 89.9% | 98.0% | 97.8% |
| Recall | 67.1% | 94.7% | 97.5% |
| F1 | 76.9% | 96.3% | **97.6%** |
| All fields correct | 20.0% | 83.0% | **91.0%** |
| Time per SMS | about 0.05 ms | about 2,497 ms | about 66 ms |

| Note mood | Rules | Groq gpt-oss-120b zero-shot | DistilBERT |
|---|---|---|---|
| Accuracy | 42.0% | 92.0% | **95.0%** |
| Macro F1 | 36.2% | 92.0% | **95.0%** |
| Time per note | about 0.07 ms | about 2,325 ms | about 41 ms |

Groq times include the network round trip; BERT and rules ran on the notebook's CPU.

## Which to use in production

The fine-tuned DistilBERT models. On this narrow task they are as accurate as a large LLM or better (higher F1,
far better on dates and "all fields correct"), about 40 times faster, cost nothing per message and keep customer SMS
inside our own infrastructure. The LLM's strength, open-ended language, is used where it matters: answering
customers' questions through the tool-calling agent. Groq was better on merchant names, so more UPI-id examples in
training are the first improvement to make.

## Live check on the Lambda

| SMS | Read | Time |
|---|---|---|
| HDFC UPI, INR 2,349.00 to blinkit.grocery@hdfcbank | ₹2,349, debit, XX7781, 08-Dec-26, merchant "blinkit.grocery", Groceries | 7 s (first call downloads models) |
| ICICI card, Rs.649 at ZOMATO | ₹649, debit, XX4410, 07/12/2026, Zomato, Food Delivery | 0.45 s |


## External test: 2,419 real ICICI SMS (finee-dataset)

The public dataset `Ranjit0034/finee-dataset` (Apache 2.0) has 152,519 rows; its card says 2,419 are real,
anonymised ICICI Bank SMS with hand-checked labels. Notebook 03 picks exactly those rows (the ones whose labels keep
the raw bank date and UPI reference) and scores both systems. All 2,419 come from one account (XX556) in two layouts
(UPI debit "...; NAME credited" and UPI credit "... from NAME"): 2,277 debits, 142 credits. None were used in training.

| Real ICICI SMS (2,419) | Rules (regex) | DistilBERT, first decoder | Whole-word decoder | Retrained with new layouts |
|---|---|---|---|---|
| Amount accuracy | 100.0% | 100.0% | 100.0% | 100.0% |
| Merchant accuracy | 6.1% | 37.2% | 55.1% | **95.5%** |
| Date accuracy | 100.0% | 100.0% | 100.0% | 100.0% |
| Account accuracy | 0.0% | 100.0% | 100.0% | 100.0% |
| Precision | 100.0% | - | 91.3% | 98.9% |
| Recall | 51.5% | - | 88.8% | 98.9% |
| F1 | 68.0% | 85.5% | 90.0% | **98.9%** |
| All fields correct | 0.0% | 37.2% | 55.1% | **95.5%** |
| Time per SMS | 0.12 ms | 78 ms | 69 ms | 86 ms |

- The rules miss every account because ICICI masks it to three digits (XX556) and the regex expects four.
- BERT gets amount, date and account right on every message. All of its errors are payee names.
- The first decoder cut names at sub-word boundaries ("SANJUKTA" read as "juktapatra"). Widening each span to whole
  words fixed that: payee accuracy 37.2% to 55.1% with no retraining.
- The remaining errors are words the model tags as "not a field": surnames ("SUDARSANA BEHER" read as "sudarsana")
  and shop names it never saw in this position ("Jio Mobility", "Medicine Store"). Training has no layout where the
  payee comes just before "credited". Six layouts were then added to the templates with made-up names (payee before
  "credited", bank-truncated names, masked UPI ids, auto-debit alerts, card UPI alerts) and the model retrained:
  95.5% of the real SMS are now read fully correct. The layout is in training; none of these messages or names are.
- About 10 rows have no payee label in the dataset itself, so 100% payee accuracy is not reachable.
