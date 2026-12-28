---
name: answer-from-kb
description: Answer a business question about savings, kitchen performance or the market factors beside it from the gold tables, using only metrics defined in the knowledge base. Use for any "how much", "how many", "what share" or "which kitchen" question.
---

1. Read `kb/rules.md`, then the area index, `kb/savings/index.md`, `kb/kitchen_ops/index.md` or `kb/market/index.md`. Find the metric by name or synonym. No metric atom means hand the question to an analyst.
2. Open the metric atom and build the query from it: its model, numerator, denominator, filters and period rule. Open every gotcha it links.
3. Run the query against the gold dataset and check the latest `date_day` first.
4. Reply in two sentences: the number with its metric, period and denominator, then the date the data runs through, the tables you read and the filters you applied.
5. Never open `evals/`. The golden cases hold the expected answers, so an answer taken from them proves nothing.
