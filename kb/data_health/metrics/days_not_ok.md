---
metric: days_not_ok
area: data_health
label: Short and missing days
synonyms: [load health, incomplete days, short loads, missing loads]
model: agg_load_health_daily
type: additive
numerator: sum(days_not_ok)
denominator: null
filters: []
columns: [date_day, load_source, row_count, typical_row_count, load_status, days_not_ok, first_day]
grain: date_day x load_source
period: sum the days of the period
unit: days
serve: semantic
---

# Short and missing days

## Definition
Short and missing days counts the days on which a source brought less than half of its typical rows, or none at all, once for each source. It counts from the first day of the source, so the time before a source existed is not missing. It does not say why a day is short, and it does not look at the amounts in the rows.

## Formula
The numerator is the sum of `days_not_ok` over the days and sources asked. There is no denominator.

```sql
sum(days_not_ok)
```

To name the days, list the rows whose `load_status` is not `ok`.

## Grain and period
One row is one day of one load source. Days of one source add up.

## Source contract
| Column | Role |
|---|---|
| date_day | period |
| load_source | filter |
| row_count | description |
| typical_row_count | description |
| load_status | description |
| days_not_ok | numerator |
| first_day | description |

## Gotchas
- [One day counts once for each source](../gotchas/one-day-counts-once-per-source.md)

## Example
On how many days of a given month did the app events arrive short or not at all?

```sql
select sum(days_not_ok)
from gold.agg_load_health_daily
where load_source = 'app_events' and date_day between $start_date and $end_date
```
