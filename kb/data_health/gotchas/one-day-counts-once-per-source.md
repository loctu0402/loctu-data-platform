---
gotcha: one-day-counts-once-per-source
area: data_health
applies_to: [days_not_ok, agg_load_health_daily]
description: A day on which two sources are short counts twice when the sources are added together.
---

# One day counts once for each source

## The trap
Adding `days_not_ok` over every source and reading the sum as a number of calendar days. One bad night that hit all four sources reads as four days.

## Why it happens
The table has one row per day and source, and the column adds up across both.

## Do this instead
Filter on the sources behind the table you read, and list each day with its source. For a count of days, keep one source.

## Detection
The sum is larger than the number of days in the period, or the same day is listed more than once.
