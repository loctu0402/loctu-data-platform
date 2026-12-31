---
name: find-the-driver
description: Explain why a kitchen metric moved between two periods by splitting it by kitchen, by platform and by day. Use for "why did it drop", "what drove the increase" and "where does the change come from".
---

1. Read `${CLAUDE_PLUGIN_ROOT}/references/glossary.md`. It is the only source of definitions, and its rules decide what you may answer. The semantic views stand in place of the `gold` tables they name. If no metric fits, say so, send the person to an analyst and stop.
2. Fix two periods of the same length. If the person names one, compare it with the period of the same length just before it. For a rate, end the later period four days before the last day of data, as the glossary asks.
3. Query as steps 4 to 7 of `${CLAUDE_PLUGIN_ROOT}/skills/ask-for-a-number/SKILL.md` say, load health for both periods included. A short or missing day in one of them can be the whole move, so name it before any driver. Read the total of both periods first. If it did not move, say so and stop.
4. Split both periods by one dimension at a time, in this order:
   1. kitchen: `dim_kitchen.kitchen_id`
   2. platform: `platform` of the metric's own table
   3. day: `dim_date.date_day`, the first day of one period against the first day of the other, and so on
5. For orders and net revenue, the change of each part is its later value minus its earlier one. The changes of a cut add up to the change of the total. If they do not, the query is wrong.
6. For a rate, the parts do not add up. Compare the rate of each part in the two periods, show its orders beside it as its size, and claim no share of the change. A large move in a small part is not the driver.
7. Revenue against target has months only. Compare two whole months, and split by kitchen and platform, not by day.
8. The cut that explains the move is the one where one or two parts carry most of the change. If every cut spreads the change evenly, say that none of them explains it.

A split shows where a number moved, not why. Give a cause only if the person supplied it, and say that it came from them.

## Reply

- The metric, both periods, both totals and the change.
- The cut that explains the move, with the part that moved most and its two values.
- One line for each of the other two cuts.
- The denominator if it is a rate, the day the data runs through, the tables of the view you read, the filters you applied, and any trap from the glossary that applies.
- Every short or missing day of either period, with its source: the number may be understated. Say when that day is a public holiday, and when a period starts before the first day of a source, say from which day the data exists.
