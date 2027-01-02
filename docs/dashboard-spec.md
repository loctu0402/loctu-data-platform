# Dashboard: kitchen revenue

The dashboard answers one question: are the kitchens on their net revenue target this month, and what moves the number? It is built by hand in Sigma from this page. It has not been built yet, and no statement below has run on a warehouse.

Sigma signs in as `SIGMA_SVC` with the role `PLATFORM_ANALYST` and reads gold only. `{as_of}` is the last day in gold, and no tile reads the clock:

```sql
select max(date_day) as as_of
from ANALYTICS.GOLD.agg_kitchen_daily
```

Every rate is a sum divided by a sum over the rows the filters leave. Never average a rate. The table `agg_kitchen_daily` also holds `'all'` rows with the totals, so each tile leaves them out and adds up the detail rows. That way the filters work on every tile and no order counts twice.

## Page 1: Net revenue against target

Two filters apply to every tile on this page. Both are empty by default, which means all.

| Filter | Column | Values |
|---|---|---|
| Kitchen | `kitchen_id` | the kitchens in the statement below, shown with their zone |
| Platform | `platform` | `own_app`, `aggregator_a`, `aggregator_b` |

```sql
select kitchen_id, city_zone
from ANALYTICS.GOLD.dim_kitchen
order by kitchen_id
```

### Tile 1: Net revenue, month to date

| | |
|---|---|
| Shows | Net revenue as the large number, the target to date and the attainment under it |
| Source table | `agg_kitchen_target_monthly` |
| Filters | The month of the as-of, kitchen, platform |
| Golden case | K14 proves the attainment for all kitchens. No case proves net revenue for the running month. The serving gate compares it with the legacy. |

A kitchen that opens during a month has no target for that month, so tile 1 leaves out its revenue and tile 2 holds it. In such a month tile 1 is lower than the sum of the days, and the serving gate can show a difference on `dashboard.net_revenue`.

Net revenue:

```sql
select sum(net_revenue) as net_revenue
from ANALYTICS.GOLD.agg_kitchen_target_monthly
where month = date_trunc('month', date '{as_of}')
```

Target to date and attainment. The monthly target is spread evenly over the days of the month:

```sql
select
    sum(target_net_revenue * days_elapsed / days_in_month) as target_to_date,
    sum(net_revenue) / nullif(sum(target_net_revenue * days_elapsed / days_in_month), 0) as attainment
from ANALYTICS.GOLD.agg_kitchen_target_monthly
where month = date_trunc('month', date '{as_of}')
```

### Tile 2: Net revenue by day

| | |
|---|---|
| Shows | A line over the last 180 days, with a vertical mark on 2026-10-05 labelled "Own courier fleet" |
| Source table | `agg_kitchen_daily` |
| Filters | The 180 days up to the as-of, kitchen, platform |
| Golden case | K16 proves the same sum for a whole month. No case proves a single day. |

The mark is there because deliveries moved to the company's own fleet on that day. Delivery got faster and the on-time rate rose, so a comparison across the mark measures the switch and not the kitchens.

```sql
select
    date_day,
    sum(net_revenue) as net_revenue
from ANALYTICS.GOLD.agg_kitchen_daily
where kitchen_id != 'all' and platform != 'all'
  and date_day between dateadd(day, -179, date '{as_of}') and date '{as_of}'
group by date_day
order by date_day
```

### Tile 3: Attainment by kitchen and platform

| | |
|---|---|
| Shows | A table with one row per kitchen, one column per platform and a total for each |
| Source table | `agg_kitchen_target_monthly` |
| Filters | The month of the as-of, kitchen, platform |
| Golden case | K15 proves the measure for one kitchen in a full month. No case proves it for one platform. |

The totals use the same measure without the column they add up. They are not an average of the cells.

```sql
select
    kitchen_id,
    platform,
    sum(net_revenue) / nullif(sum(target_net_revenue * days_elapsed / days_in_month), 0) as attainment
from ANALYTICS.GOLD.agg_kitchen_target_monthly
where month = date_trunc('month', date '{as_of}')
group by kitchen_id, platform
order by kitchen_id, platform
```

### Tile 4: Orders and service, last 7 days

| | |
|---|---|
| Shows | Four numbers side by side: orders, average order value, cancel rate, on-time rate |
| Source table | `agg_kitchen_daily` |
| Filters | The 7 days up to the as-of, kitchen, platform |
| Golden case | K02 proves orders for one kitchen, K04 the on-time rate for all kitchens, both over 7 days. K08 proves the cancel rate over a month. No case proves the average order value, and the knowledge base has no metric for it. |

The average order value is net revenue over completed orders, because a cancelled order brings no revenue. The on-time rate of the last three days can still rise when a late delivery arrives.

```sql
select
    sum(orders) as orders,
    sum(net_revenue) / nullif(sum(completed_orders), 0) as average_order_value,
    (sum(orders) - sum(completed_orders)) / nullif(sum(orders), 0) as cancel_rate,
    sum(on_time_orders) / nullif(sum(completed_orders), 0) as on_time_rate
from ANALYTICS.GOLD.agg_kitchen_daily
where kitchen_id != 'all' and platform != 'all'
  and date_day between dateadd(day, -6, date '{as_of}') and date '{as_of}'
```

## Page 2: Outside factors

This note stands at the top of the page:

> The orders are synthetic. The holidays, the weather and the prices are real. Synthetic orders rise on public holidays and do not react to real weather or prices, so no finding about weather or prices may be drawn from this page. It shows how outside data reaches gold.

The page has no kitchen or platform filter, because `agg_demand_factors_daily` has one row per day for all kitchens. Case M01 expects a refusal when someone asks whether rain lowers orders.

### Tile 5: Orders, holidays and weather by day

| | |
|---|---|
| Shows | Three small charts under each other with the same days: orders, rain, highest temperature. Public holidays are shaded. |
| Source table | `agg_demand_factors_daily` |
| Filters | The 180 days up to the as-of |
| Golden case | None. The dbt test `assert_demand_orders_match_kitchen_total_row` holds the orders to `agg_kitchen_daily`. |

```sql
select date_day, orders, is_holiday, rain_mm, temp_max_c
from ANALYTICS.GOLD.agg_demand_factors_daily
where date_day between dateadd(day, -179, date '{as_of}') and date '{as_of}'
order by date_day
```

### Tile 6: Market prices by day

| | |
|---|---|
| Shows | Three small charts, each with its own axis: dong per US dollar, Brent oil per barrel and gold per ounce in US dollars |
| Source table | `agg_demand_factors_daily` |
| Filters | The 180 days up to the as-of |
| Golden case | None |

A day without a published price carries the last one, for at most seven days. After that the line has a gap.

```sql
select date_day, usd_vnd, brent_usd, gold_usd_oz
from ANALYTICS.GOLD.agg_demand_factors_daily
where date_day between dateadd(day, -179, date '{as_of}') and date '{as_of}'
order by date_day
```
