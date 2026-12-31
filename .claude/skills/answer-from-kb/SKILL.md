---
name: answer-from-kb
description: Answer a business question about savings, kitchen performance, the market factors beside it or how complete the loaded days are from the gold tables, using only metrics defined in the knowledge base. Use for any "how much", "how many", "what share" or "which kitchen" question.
---

1. Read `kb/rules.md`, then the area index, `kb/savings/index.md`, `kb/kitchen_ops/index.md`, `kb/market/index.md` or `kb/data_health/index.md`. Find the metric by name or synonym. No metric atom means hand the question to an analyst.
2. Open the metric atom and build the query from it: its model, numerator, denominator, filters and period rule. Open every gotcha it links.
3. Check the latest `date_day` of the model first. Then read load health in `gold.agg_load_health_daily`, for the period and the `load_sources` in the frontmatter of the model's table atom. Rule 10 says what to look for. Then run the query against the gold dataset.
4. Reply in two sentences: the number with its metric, period and denominator, then the date the data runs through, the tables you read and the filters you applied. Add a sentence for every short or missing day, with its source: the number may be understated. Say when that day is a public holiday, and when the period starts before the first day of a source, say from which day the data exists.
5. Never open `evals/`. The golden cases hold the expected answers, so an answer taken from them proves nothing.
