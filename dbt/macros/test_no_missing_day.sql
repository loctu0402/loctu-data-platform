{% test no_missing_day(model, column_name) %}
select calendar.date_day
from {{ ref('util_calendar') }} as calendar
left join {{ model }} as checked on calendar.date_day = checked.{{ column_name }}
where checked.{{ column_name }} is null
{% endtest %}
