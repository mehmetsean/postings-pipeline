"""Score field extraction on a generator folder.

Usage: python scripts/eval.py DIR [--replies FILE] [--model NAME]
DIR holds postings.jsonl, labels.jsonl and plan.json from the generator.
The regex baseline is scored for family A and family H apart.
Add --replies data/replies.jsonl to score saved model replies the same way,
with no Ollama running. Add --model NAME (repeatable) to score some models only.

Metric definitions:
- Fields: remote_policy, seniority, salary_min, salary_max, currency,
  years_experience (single values) and skills (a list).
- A single value is correct when it equals the label after the clean-text rule
  (clean text, then lowercase). A null label matched by a null prediction is
  correct. Exact match is correct values over all postings.
- Precision is correct non-null predictions over non-null predictions.
- Recall is correct non-null predictions over non-null labels.
- Skills use micro precision and recall over lowercased skill strings across
  all postings. A skill counts once per posting.
- Salary compares integers, so "$120k" equals 120000.
- A failed posting counts as all-null predictions, so it lowers recall.
- A ratio with an empty denominator prints n/a.
- The regex baseline returns USD when it finds no salary, so its currency
  scores equal the share of USD labels where it finds nothing.
"""

import sys

from postings_pipeline.evaluate import main

if __name__ == "__main__":
    sys.exit(main())
