---
name: weekly-report
description: Write the weekly report of the kitchens from one template, with net revenue against target, three drivers and what changed in the definitions. Use for "weekly report", "weekly summary" and "how was last week".
---

1. Read `${CLAUDE_PLUGIN_ROOT}/references/glossary.md`. It is the only source of definitions, and its rules decide what you may report. The semantic views stand in place of the `gold` tables they name.
2. Take the week the person names, or the last full week from Monday to Sunday that the data covers. Compare it with the week before. Query as steps 4 to 7 of `${CLAUDE_PLUGIN_ROOT}/skills/ask-for-a-number/SKILL.md` say. Read load health for both weeks and put every short or missing day under the title, with its source: the numbers of its week may be understated. Say when that day is a public holiday, and when a week starts before the first day of a source, say from which day the data exists.
3. Read net revenue, orders and the on-time delivery rate for both weeks, and revenue against target for the month in which the week ends. If the week includes the last day of data or one of the three days before it, the on-time rate can still change: write "provisional" beside it and in its Change cell, and give no change. There is no weekly target, so never present the monthly figure as one.
4. Find three drivers of the change in net revenue: the kitchen, the platform and the day whose net revenue changed most. Take the changes from the two weeks, day by day from Monday to Sunday.
5. For the definitions, ask for last week's report and compare the Definitions section in it with the glossary word by word. Report each difference. Without that report, write "No earlier report to compare with".
6. Fill `${CLAUDE_PLUGIN_ROOT}/templates/weekly-report.md`. Keep its headings and their order. Where a number cannot be read, write "not available" and the reason. Never estimate one.

## Reply

The filled template and nothing before or after it.
