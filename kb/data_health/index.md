---
area: data_health
owners: ["@loctu0402"]
description: Whether each source arrived in full, short or not at all on each day, from the first day it holds rows.
---

# Data health

## Scope
A day can be loaded and still hold only part of its rows, and a number over such a day is understated. This area says, for each day and each load source, whether the rows arrived as usual. Analysts and the analytics agent read it beside a number of [savings](../savings/index.md), [kitchen operations](../kitchen_ops/index.md) or [market](../market/index.md), and they answer from one gold model, `agg_load_health_daily`. The load sources are the four feeds that bring rows for every business day: `kitchen_orders`, `kitchen_deliveries`, `wallet_transactions` and `app_events`.

## Metrics
| Metric | What it answers | Model |
|---|---|---|
| [Short and missing days](metrics/days_not_ok.md) | On how many days a source arrived short or not at all | agg_load_health_daily |

## Tables
| Table | One row is |
|---|---|
| [agg_load_health_daily](tables/agg_load_health_daily.md) | One day of one load source |

## Gotchas
| Gotcha | Applies to |
|---|---|
| [One day counts once for each source](gotchas/one-day-counts-once-per-source.md) | days_not_ok, agg_load_health_daily |

## Changelog
[changelog.md](changelog.md) records the changes of the table.

## Out of scope
The area says that rows are fewer than usual, not why, so a question about the cause goes to an analyst. It does not measure the feeds that bring no steady number of rows a day: new accounts, the interest rate, the list of kitchens, the sheet of the operations team and the public feeds. It counts rows, so it does not notice a wrong amount in a row that arrived.
