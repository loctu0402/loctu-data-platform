{% macro apply_policies() -%}
    {%- if execute and target.name in ['prod', 'staging'] -%}
        {%- set policy_database = 'ANALYTICS' if target.name == 'staging' else target.database -%}
        {%- set governance = policy_database ~ '.GOVERNANCE' -%}
        {%- set references = run_query(
            "select lower(ref_database_name || '.' || ref_schema_name || '.' || ref_entity_name) as name from table("
            ~ policy_database ~ ".information_schema.policy_references(policy_name => '" ~ governance ~ ".KITCHEN_ROWS'))"
        ) -%}
        {%- set protected = references.columns[0].values() -%}
        {%- set partner_relations = [] -%}
        {%- for node in graph.nodes.values() if node.resource_type == 'model' -%}
            {%- set relation = adapter.get_relation(node.database, node.schema, node.alias) -%}
            {%- if relation -%}
                {%- for column in node.columns.values() if column.meta.masking_policy %}
                    alter {{ relation.type }} {{ relation }} modify column {{ column.name }}
                    set masking policy {{ governance }}.{{ column.meta.masking_policy }} force;
                    {%- do log('Set ' ~ column.meta.masking_policy ~ ' on ' ~ relation ~ '.' ~ column.name, info=True) -%}
                {%- endfor -%}
                {%- set name = (node.database ~ '.' ~ node.schema ~ '.' ~ node.alias) | lower -%}
                {%- if node.config.meta.row_access and name not in protected %}
                    alter {{ relation.type }} {{ relation }} add row access policy {{ governance }}.KITCHEN_ROWS on ({{ node.config.meta.row_access }});
                    {%- do log('Add KITCHEN_ROWS to ' ~ relation, info=True) -%}
                {%- endif -%}
                {%- if node.config.meta.partner_reads -%}
                    {%- do partner_relations.append(relation) -%}
                {%- endif -%}
            {%- endif -%}
        {%- endfor -%}
        {%- set gold = target.database ~ '.' ~ generate_schema_name('gold', none) %}
        grant select on all tables in schema {{ gold }} to role PLATFORM_ANALYST;
        grant select on all tables in schema {{ gold }} to role PLATFORM_PII_READER;
        {%- for relation in partner_relations %}
            grant select on table {{ relation }} to role PLATFORM_KITCHEN_PARTNER;
        {%- endfor -%}
    {%- endif -%}
{%- endmacro %}
