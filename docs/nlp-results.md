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
