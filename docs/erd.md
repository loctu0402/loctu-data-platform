# Data model: the gold tables, their keys and their grain

This page is the logical model of gold: the tables, what one row of each is, and how they join. The physical model is the contract of each table, with every column, its type and its tests: [kitchen](../dbt/models/gold/ops/_ops__models.yml), [savings](../dbt/models/gold/savings/_savings__models.yml) and [market](../dbt/models/gold/market/_market__models.yml). Which model is built from which is in the [lineage picture](lineage.svg).

## Keys and relationships

The diagram shows keys and measures only. `PK` marks the columns of the grain, and `FK` marks a column with a `relationships` test in dbt. Every line in the diagram is such a test.

```mermaid
erDiagram
    dim_kitchen |o--o{ fct_orders : kitchen_id
    dim_date ||--o{ fct_orders : order_date

    fct_orders["fct_orders (fact)"] {
        varchar order_id PK
        varchar kitchen_id FK
        date order_date FK
        number net_amount
        number rating
        float prep_minutes
        float delivery_minutes
        boolean is_completed
        boolean is_on_time
    }
    dim_kitchen["dim_kitchen (dimension)"] {
        varchar kitchen_id PK
    }
    dim_date["dim_date (dimension)"] {
        date date_day PK
    }
    agg_kitchen_daily["agg_kitchen_daily (aggregate)"] {
        date date_day PK
        varchar kitchen_id PK
        varchar platform PK
        number orders
        number completed_orders
        number on_time_orders
        number net_revenue
        float delivery_minutes_sum
        number rating_sum
        number rating_count
    }
    agg_kitchen_target_monthly["agg_kitchen_target_monthly (aggregate)"] {
        date month PK
        varchar kitchen_id PK
        varchar platform PK
        number orders
        number net_revenue
        number target_orders
        number target_net_revenue
        number days_elapsed
        number days_in_month
    }
    fct_savings_daily["fct_savings_daily (fact)"] {
        date date_day PK
        number aum_end
        number cash_in_amount
        number cash_out_amount
        number interest_amount
        number net_flow_amount
        number funded_accounts
        number new_funded_accounts
        number reactivated_accounts
        number churned_accounts
        number depositing_accounts
        number withdrawing_accounts
        float annual_rate
    }
    agg_savings_flow_daily["agg_savings_flow_daily (aggregate)"] {
        date date_day PK
        varchar txn_type PK
        varchar channel PK
        varchar segment PK
        number amount
        number txn_count
        number accounts
    }
    fct_deposit_funnel_daily["fct_deposit_funnel_daily (fact)"] {
        date date_day PK
        number users_opened
        number users_started_deposit
        number users_deposited
    }
    dim_account["dim_account (dimension)"] {
        varchar account_id PK
        number current_balance
    }
    agg_demand_factors_daily["agg_demand_factors_daily (aggregate)"] {
        date date_day PK
        number orders
        number net_revenue
        float rain_mm
        float temp_max_c
        float usd_vnd
        float brent_usd
        float gold_usd_oz
    }
```

Only `fct_orders` has foreign keys with a test. Its `kitchen_id` may be empty, because no test forbids it, so that line reads "zero or one kitchen".

The other tables stand alone for these reasons:

- `agg_kitchen_daily` holds the value `'all'` in `kitchen_id` for its total rows, and `dim_kitchen` has no such kitchen. The [semantic view](../snowflake/semantic/kitchen_revenue.sql) leaves the total rows out and then joins this table and `agg_kitchen_target_monthly` to `dim_kitchen` and `dim_date`.
- `agg_kitchen_target_monthly` could be joined to `dim_kitchen` and `dim_date`, but no test checks it.
- `fct_savings_daily`, `agg_savings_flow_daily` and `fct_deposit_funnel_daily` hold no account id, so nothing joins them to `dim_account`.
- Every daily table can be joined to `dim_date` on `date_day`, but no test checks it.

| Model | Type | Grain | One row is |
|---|---|---|---|
| `fct_orders` | fact | `order_id` | one kitchen order with its delivery outcome |
| `dim_kitchen` | dimension | `kitchen_id` | one kitchen |
| `dim_date` | dimension | `date_day` | one calendar day |
| `agg_kitchen_daily` | aggregate | `date_day x kitchen_id x platform` | one day for one kitchen and platform, or for `'all'` of them |
| `agg_kitchen_target_monthly` | aggregate | `month x kitchen_id x platform` | one month for one kitchen and platform that has a target |
| `fct_savings_daily` | fact | `date_day` | one day of the whole savings product |
| `agg_savings_flow_daily` | aggregate | `date_day x txn_type x channel x segment` | one day for one direction, channel and segment, or for `'all'` channels or segments |
| `fct_deposit_funnel_daily` | fact | `date_day` | one day of the deposit funnel in the app |
| `dim_account` | dimension | `account_id` | one savings account with its state on the as-of |
| `agg_demand_factors_daily` | aggregate | `date_day` | one day of all kitchens beside the weather, the holidays and three market prices |

## Layers and what each may read

```mermaid
flowchart LR
    raw["Raw tables<br/>database RAW"] --> staging["Silver: staging<br/>stg_"]
    calendar["Silver: util_calendar<br/>reads no table"] --> intermediate["Silver: intermediate<br/>int_"]
    staging --> intermediate
    staging --> gold["Gold<br/>fct_, dim_, agg_"]
    intermediate --> gold
    gold -->|"an aggregate reads another gold model"| gold
    gold --> readers["Dashboard, report<br/>and semantic view"]
```

- Only a staging model reads a raw table. Rule R2 of [`tools/ports.py`](../tools/ports.py) fails any other model that does.
- A staging model reads no staging, intermediate or gold model. The structure round checks this with `dbt_project_evaluator`.
- The dashboard, the report and the semantic view depend on gold models only. Rule R3 checks this on `_exposures.yml`.

The models in `dbt/models/one_to_one/` are outside these rules. They copy the legacy scripts for the comparison and leave at the cutover.

## The same things in standard terms

| Here | Medallion | dbt convention | Kimball |
|---|---|---|---|
| `RAW`, declared in `dbt/models/bronze/` | bronze | sources | no counterpart |
| Silver, `stg_` models | silver | staging | no counterpart |
| Silver, `int_` models | silver | intermediate | no counterpart |
| `util_calendar`, in the schema `silver` | no exact counterpart | no exact counterpart | no counterpart, the date dimension is `dim_date` |
| Gold, all models | gold | marts | the dimensional model |
| `fct_orders` | gold | marts | transaction fact table |
| `fct_savings_daily`, `fct_deposit_funnel_daily` | gold | marts | periodic snapshot fact table with one row per day |
| `agg_` models | gold | marts | aggregate fact table. `agg_kitchen_target_monthly` also holds targets, and `agg_demand_factors_daily` outside factors |
| `dim_kitchen`, `dim_date` | gold | marts | dimension. In the semantic view the two kitchen aggregates share both, as a conformed dimension is shared |
| `dim_account` | gold | marts | dimension with the latest state only and no history |
| `dbt/models/one_to_one/` | no counterpart | no counterpart | no counterpart |

Medallion has one silver layer where dbt has two, so staging and intermediate share the schema `silver` here.

## One legacy script beside its models

The legacy script [`fct_orders.sql`](https://github.com/loctu0402/airflow-bigquery-legacy/blob/main/airflow/dags/sql/dml/fct_orders.sql) cleans, joins and measures in one file. Four models replace it:

| Part of the script | Model |
|---|---|
| Cleans the orders | `stg_kitchen__orders` |
| Cleans the deliveries | `stg_kitchen__deliveries` |
| Joins the two and computes the minutes | `int_kitchen__orders_enriched` |
| Keeps one row per order with the on-time flag | `fct_orders` |

The [inventory](../migration/inventory.md#jobs) has the same list for every script.
