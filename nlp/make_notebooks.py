"""Build the two Colab notebooks from the tested modules, so the notebooks run exactly the code the tests check.

    python nlp/make_notebooks.py   ->  notebooks/01_make_data.ipynb, 02_train_evaluate.ipynb, 03_real_sms_test.ipynb
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "notebooks"


def md(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip().splitlines(keepends=True)}


def code(text):
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip().splitlines(keepends=True)}


def module(path, name=None):
    name = name or pathlib.Path(path).name
    return code(f"%%writefile {name}\n" + (ROOT / path).read_text())


def notebook(cells, gpu=False):
    meta = {"kernelspec": {"name": "python3", "display_name": "Python 3"}, "language_info": {"name": "python"},
            "colab": {"provenance": []}}
    if gpu:
        meta["accelerator"] = "GPU"
        meta["colab"]["gpuType"] = "T4"
    return {"nbformat": 4, "nbformat_minor": 0, "metadata": meta, "cells": cells}


SETUP = """
# Connect Google Drive (files are kept there between the two notebooks) and read your keys from Colab secrets.
from google.colab import auth, drive, userdata
drive.mount('/content/drive')
import json, pathlib
OUT = pathlib.Path('/content/drive/MyDrive/spend-tracker-nlp')
OUT.mkdir(parents=True, exist_ok=True)
GROQ_KEY = userdata.get('GROQ_API_KEY')
auth.authenticate_user()
import gspread
from google.auth import default
gc = gspread.authorize(default()[0])
print('Working folder: Google Drive > My Drive > spend-tracker-nlp')
"""

NB1 = [
    md("""
# Notebook 1: make and label the training data

**What this does**
1. Makes 1,500 template bank/UPI SMS with exact labels (amount, merchant, date, account).
2. Asks **Groq** (`openai/gpt-oss-20b`) to write about 500 more realistic SMS and copy out the fields; messages whose copied
   fields don't appear in the text are thrown away.
3. Asks Groq to write about 1,200 short payment notes, each labelled **positive / neutral / negative / regret**,
   in English, Hinglish and casual texting style.
4. Keeps a **test set** aside (200 SMS, including 3 SMS layouts the model never trains on, and 200 notes) and puts it
   into two Google Sheets for you to **check by hand**.

**Before you run it**
- Click the **key icon** on the left → **Add new secret** → name `GROQ_API_KEY`, paste your Groq key, switch
  **Notebook access** on.
- Then **Runtime → Run all**. Allow the Google Drive and Google account pop-ups.

It takes about **30 minutes**, because Groq's free tier allows about 8,000 tokens a minute. If it stops halfway,
run it again: finished batches are kept and skipped. The whole notebook uses about 130,000 of the 200,000 free daily tokens.
"""),
    code(SETUP),
    md("The next cells save the project's own code files into this Colab session."),
    module("nlp/sms_data.py"), module("nlp/groq_client.py"), module("nlp/evaluate.py"), module("nlp/pipeline.py"),
    md("## Generate with Groq"),
    code("""
from groq_client import Groq
import pipeline
groq = Groq(GROQ_KEY, model='openai/gpt-oss-20b')
pipeline.generate_sms(groq, OUT / 'groq_sms_raw.jsonl', calls=25, per_call=20)
pipeline.generate_notes(groq, OUT / 'groq_notes_raw.jsonl', per_call=25)
print('Tokens used in this run:', f'{groq.tokens_used:,}')
"""),
    md("## Build the training and test sets"),
    code("""
groq_rows, rejected = pipeline.parse_groq_sms(OUT / 'groq_sms_raw.jsonl')
notes = pipeline.parse_notes(OUT / 'groq_notes_raw.jsonl')
print(f'Groq SMS kept: {len(groq_rows)} (dropped {rejected} whose labels did not match the text)')
print(f'Notes kept: {len(notes)}')
data = pipeline.build_datasets(groq_rows, notes)
for name, rows in data.items():
    with open(OUT / f'{name}.jsonl', 'w') as fh:
        fh.writelines(json.dumps(r) + '\\n' for r in rows)
    print(f'{name}: {len(rows)}')
"""),
    md("## Create the two hand-check sheets"),
    code("""
def make_sheet(title, rows):
    try:
        sh = gc.open(title)
        print(f'"{title}" already exists, so it was NOT overwritten (your checks are safe). Delete it in Drive to start again.')
        return sh.url
    except gspread.SpreadsheetNotFound:
        sh = gc.create(title)
    ws = sh.sheet1
    ws.resize(rows=len(rows), cols=len(rows[0]))
    ws.update(values=rows, range_name='A1', value_input_option='RAW')
    ws.freeze(rows=1)
    return sh.url

print('SMS sheet:  ', make_sheet('NLP check - SMS', pipeline.sms_sheet_rows(data['sms_test'])))
print('Notes sheet:', make_sheet('NLP check - notes', pipeline.note_sheet_rows(data['notes_test'])))
"""),
    md("""
## Now check the two sheets by hand (about 45 to 60 minutes)

Open the two links printed above (they are also in Google Drive).

**NLP check - SMS** (200 rows; Groq rows are at the top and need the closest look)
- For each row, check that `amount`, `merchant`, `date` and `account` match the SMS.
- To fix a field, **copy and paste the exact text from the SMS** (same spelling and capitals). Leave it empty if
  the SMS doesn't have it. `amount` is the transaction amount, never the balance.
- If the SMS is unrealistic or confusing, type `drop` in the `status` column.
- Rows with `source` = `template` were labelled by the code itself, so just skim them.

**NLP check - notes** (200 rows)
- Check each `label`: **positive** = happy with it; **neutral** = just a fact, no feeling; **negative** = unhappy
  with the product, price or service; **regret** = wishes they hadn't spent at all (impulse, didn't need it, waste).
- Change the label if it's wrong, or type `drop` in `status`.

Keep a count of how many you changed: it goes in your report ("I checked 200 SMS and 200 notes and corrected N").
Then open **Notebook 2**.
"""),
]

NB2 = [
    md("""
# Notebook 2: train the two DistilBERT models, compare them, publish them

**What this does**
1. Reads your hand-checked sheets (the test set).
2. Fine-tunes **DistilBERT** twice: an **NER** model that tags amount, merchant, date and account in an SMS, and a
   **mood** model that labels a note positive / neutral / negative / regret.
3. Exports each to **ONNX with int8 weights** (small and fast on a normal CPU, which is what the Lambda has).
4. Compares three approaches on the test set: **rules** (regular expressions), **Groq zero-shot**
   (`openai/gpt-oss-120b`, a separate free daily quota) and **your fine-tuned BERT**, for accuracy, F1 and speed.
5. Uploads the two models to your **Hugging Face** account so the Lambda can download them.

**Before you run it**
- **Runtime → Change runtime type → T4 GPU** → Save.
- Secrets (key icon): `GROQ_API_KEY` (as before) and `HF_TOKEN` (your Hugging Face **write** token), both with
  Notebook access on.
- **Runtime → Run all**. About 25 minutes; the Groq comparison is the slow part.
"""),
    code("!pip -q install onnx onnxruntime"),
    code(SETUP),
    module("nlp/sms_data.py"), module("nlp/groq_client.py"), module("nlp/evaluate.py"), module("nlp/pipeline.py"),
    module("nlp/train.py"), module("app/nlp.py", "app_nlp.py"), module("app/rules.py", "app_rules.py"),
    md("## Load the data and your checked test sets"),
    code("""
import pipeline, torch
load = lambda name: [json.loads(line) for line in open(OUT / f'{name}.jsonl')]
sms_train, notes_train = load('sms_train'), load('notes_train')
sms_test, sms_problems = pipeline.read_checked_sms(gc.open('NLP check - SMS').sheet1.get_all_values())
notes_test, note_problems = pipeline.read_checked_notes(gc.open('NLP check - notes').sheet1.get_all_values())
print(f'Training: {len(sms_train)} SMS, {len(notes_train)} notes')
print(f'Test (hand-checked): {len(sms_test)} SMS, {len(notes_test)} notes')
for p in sms_problems + note_problems:
    print('  needs fixing in the sheet ->', p)
if sms_problems or note_problems:
    print('These rows are left out. Fix them in the sheet and run this cell again if you want them included.')
print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none (Runtime > Change runtime type > T4 GPU)')
"""),
    md("## Train the NER model (SMS reader)"),
    code("""
import random, train
from sms_data import MOOD_LABELS, NER_LABELS
random.Random(0).shuffle(sms_train)
model, tok = train.load_base('ner')
examples = train.ner_examples(sms_train, tok)
cut = int(len(examples) * 0.9)
ner_model = train.fine_tune(model, tok, examples[:cut], examples[cut:], epochs=4)
ner_mb = train.export_onnx(ner_model, tok, NER_LABELS, OUT / 'models' / 'ner', token_level=True)
"""),
    md("## Train the mood model (note sentiment)"),
    code("""
random.Random(0).shuffle(notes_train)
model, tok = train.load_base('mood')
examples = train.mood_examples(notes_train, tok)
cut = int(len(examples) * 0.9)
mood_model = train.fine_tune(model, tok, examples[:cut], examples[cut:], epochs=4)
mood_mb = train.export_onnx(mood_model, tok, MOOD_LABELS, OUT / 'models' / 'mood', token_level=False)
"""),
    md("## Compare rules, Groq zero-shot and fine-tuned BERT on the hand-checked test set"),
    code("""
import os, app_nlp, app_rules
from groq_client import Groq
from IPython.display import Markdown, display
os.environ['NLP_MODEL_DIR'] = str(OUT / 'models')
app_nlp.reset()
BASELINE = 'openai/gpt-oss-120b'
RUN_GROQ_BASELINE = False   # True re-runs the slow Groq comparison (about 20 min, uses Groq's daily quota)
gq = Groq(GROQ_KEY, model=BASELINE)

def bert_sms(text):
    o = app_nlp.read_sms(text)
    return {'amount': o['amount'], 'merchant': o['merchant'], 'date': o['date'], 'account': o['account_last4']}

results, table_md = pipeline.compare(
    sms_test, notes_test,
    {'Rules (regex)': lambda t: pipeline.rules_sms(app_rules.rules_extract, t),
     **({f'Groq zero-shot ({BASELINE})': lambda t: pipeline.groq_sms(gq, t)} if RUN_GROQ_BASELINE else {}),
     'DistilBERT fine-tuned (ONNX int8)': bert_sms},
    {'Rules (keywords)': lambda t: pipeline.rules_mood(app_rules.rules_sentiment, t),
     **({f'Groq zero-shot ({BASELINE})': lambda t: pipeline.groq_mood(gq, t)} if RUN_GROQ_BASELINE else {}),
     'DistilBERT fine-tuned (ONNX int8)': lambda t: app_nlp.read_mood(t)['label']})
results['model_size_mb'] = {'ner': round(ner_mb, 1), 'mood': round(mood_mb, 1)}
(OUT / 'results.md').write_text(table_md)
(OUT / 'results.json').write_text(json.dumps(results, indent=2))
display(Markdown(table_md))
print('Model sizes (MB):', results['model_size_mb'])
print('Groq times include the network round trip; BERT runs on this notebook\\'s CPU.')
"""),
    code("""
# Where does BERT go wrong? (useful for the report)
from evaluate import normalise
print('BERT mood confusion (rows = true label, columns = predicted):')
conf = results['notes']['DistilBERT fine-tuned (ONNX int8)']['confusion']
print('            ' + ''.join(f'{c:>10}' for c in MOOD_LABELS))
for g in MOOD_LABELS:
    print(f'{g:>10}  ' + ''.join(f'{conf[g][p]:>10}' for p in MOOD_LABELS))
print()
print('Some SMS that BERT got wrong:')
shown = 0
for r in sms_test:
    p, g = normalise(bert_sms(r['text'])), normalise(r['fields'])
    bad = [k for k in g if g[k] != p[k]]
    if bad and shown < 8:
        shown += 1
        print('-', r['text'][:110])
        for k in bad:
            print(f'    {k}: expected {g[k]!r}, got {p[k]!r}')
"""),
    md("## Publish the models to Hugging Face"),
    code("""
from huggingface_hub import HfApi
api = HfApi(token=userdata.get('HF_TOKEN'))
REPO = f"{api.whoami()['name']}/spend-tracker-nlp"
api.create_repo(REPO, exist_ok=True)
(OUT / 'models' / 'README.md').write_text(f'''---
license: apache-2.0
base_model: distilbert-base-uncased
---
# Spend tracker NLP models

Two DistilBERT models fine-tuned for a student project (UPI and bank SMS spend tracker), exported to ONNX with int8 weights.

- `ner/`: tags AMOUNT, MERCHANT, DATE and ACCOUNT in Indian bank and UPI SMS (BIO token labels).
- `mood/`: labels a payment note positive, neutral, negative or regret.

Trained only on synthetic SMS (templates plus Groq-written) and Groq-written notes; no real customer data.

## Results on the hand-checked test set

{table_md}
''')
api.upload_folder(folder_path=str(OUT / 'models'), repo_id=REPO, commit_message='Upload fine-tuned NER and mood models')
print('Uploaded. Tell Claude:  NLP_MODEL_REPO =', REPO)
"""),
]


NB3 = [
    md("""
# 03 · Test on 2,419 real ICICI bank SMS (finee-dataset)

The public Hugging Face dataset `Ranjit0034/finee-dataset` (Apache 2.0) has 152,519 rows. Its card says 2,419 of
them are **real, anonymised ICICI Bank SMS with hand-checked labels**; the rest are synthetic. The real rows are the
ones whose labels keep the bank's raw date and the UPI reference, so this notebook picks exactly those, saves them as
`finee_real_icici_sms_2419.csv`, and scores the regex rules and your fine-tuned BERT on them.

No GPU, no Drive and no keys needed. **Runtime → Run all**, about 5 minutes (most of it is the 200 MB download).
"""),
    code("!pip -q install onnxruntime tokenizers huggingface_hub"),
    module("nlp/evaluate.py"), module("app/nlp.py", "app_nlp.py"), module("app/rules.py", "app_rules.py"),
    md("## Pick out the 2,419 real SMS"),
    code("""
import csv, json
from huggingface_hub import hf_hub_download

rows, seen = [], set()
for split in ('train', 'valid', 'test'):
    path = hf_hub_download('Ranjit0034/finee-dataset', f'data/{split}.jsonl', repo_type='dataset')
    for line in open(path, encoding='utf-8'):
        if 'reference' not in line:
            continue
        m = json.loads(line)['messages']
        try:
            o = json.loads(m[2]['content'])
        except ValueError:
            continue
        # real rows: raw bank date + UPI reference; synthetic rows carry category / bank / language instead
        if o.get('reference') and o.get('date') and not (o.get('category') or o.get('language') or o.get('bank')):
            sms = m[1]['content'].split('\\n\\n', 1)[1]
            if sms not in seen:
                seen.add(sms)
                rows.append({'sms': sms, 'amount': o.get('amount'), 'txn_type': o.get('type'),
                             'account': o.get('account'), 'date': o.get('date'),
                             'merchant': o.get('beneficiary') or o.get('merchant') or '',
                             'is_p2m': o.get('is_p2m'), 'reference': o.get('reference'), 'hf_split': split})

with open('finee_real_icici_sms_2419.csv', 'w', newline='', encoding='utf-8') as fh:
    w = csv.DictWriter(fh, fieldnames=['id'] + list(rows[0]))
    w.writeheader()
    for i, r in enumerate(rows, 1):
        w.writerow({'id': i, **r})
debits = sum(r['txn_type'] == 'debit' for r in rows)
print(f'{len(rows)} real SMS: {debits} debit, {len(rows) - debits} credit; accounts: {sorted({r["account"] for r in rows})}')
print('Saved finee_real_icici_sms_2419.csv')
"""),
    md("## Score the rules and BERT"),
    code("""
import os, time, app_nlp, app_rules
from evaluate import normalise, sms_scores, table
from IPython.display import Markdown, display
os.environ['NLP_MODEL_REPO'] = 'Sakshimishra12/spend-tracker-nlp'
app_nlp.reset()

def bert(t):
    o = app_nlp.read_sms(t)
    return {'amount': o['amount'], 'merchant': o['merchant'], 'date': o['date'], 'account': o['account_last4']}

def rules(t):
    o = app_rules.rules_extract(t)
    return {'amount': o['amount'], 'merchant': o['merchant'], 'date': o['date'], 'account': o['account_last4']}

gold = [{'amount': r['amount'], 'merchant': r['merchant'] or None, 'date': r['date'], 'account': r['account']} for r in rows]
bert(rows[0]['sms'])   # load the model once so its download is not timed
results, preds = {}, {}
for name, fn in {'Rules (regex)': rules, 'DistilBERT fine-tuned (ONNX int8)': bert}.items():
    t0 = time.perf_counter()
    preds[name] = [fn(r['sms']) for r in rows]
    ms = (time.perf_counter() - t0) * 1000 / len(rows)
    results[name] = {**sms_scores(gold, preds[name]), 'ms_per_sms': ms}
table_md = table(results)
open('finee_results.md', 'w').write(f'Real ICICI SMS (finee-dataset), {len(rows)} messages\\n\\n' + table_md)
display(Markdown(table_md))
"""),
    code("""
# Where BERT goes wrong on real SMS
from collections import Counter
wrong = Counter()
examples = []
for r, g, p in zip(rows, gold, preds['DistilBERT fine-tuned (ONNX int8)']):
    g, p = normalise(g), normalise(p)
    bad = [k for k in g if g[k] != p[k]]
    wrong.update(bad)
    if bad and len(examples) < 10:
        examples.append((r['sms'], [(k, g[k], p[k]) for k in bad]))
print('Wrong fields:', dict(wrong))
for sms, bad in examples:
    print('-', sms[:120])
    for k, want, got in bad:
        print(f'    {k}: expected {want!r}, got {got!r}')
"""),
    code("""
from google.colab import files
files.download('finee_real_icici_sms_2419.csv')
files.download('finee_results.md')
"""),
]


def main():
    OUT.mkdir(exist_ok=True)
    for name, cells, gpu in (("01_make_data.ipynb", NB1, False), ("02_train_evaluate.ipynb", NB2, True),
                            ("03_real_sms_test.ipynb", NB3, False)):
        (OUT / name).write_text(json.dumps(notebook(cells, gpu), indent=1, ensure_ascii=False))
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
