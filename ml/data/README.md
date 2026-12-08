# ml/data — SYNTHETIC data only

Everything in this folder is **generated** by `python ml/generate_dataset.py`
(or `python ml/run_all.py`) from hand-written templates and the default
phrases in `shared/vocabulary/phrases.json`, with a fixed random seed.

- It is **synthetic**. It contains no real person's messages, history or
  personal data. Every record carries `"synthetic": true`; the first line of
  `synthetic_corpus.jsonl` is a header (`"_header": true`) with the generator
  statistics.
- Record format: `{"tokens": [...word ids...], "text": ..., "domain": ...,
  "template": ..., "split": "train"|"test", "synthetic": true}`.
- The train/test split is by template (see `ml/generate_dataset.py`).

Do not add real user data here. Personalisation happens only on the device,
in the user's profile, and only with `consent.learn_from_history`.
