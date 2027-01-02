FROM apache/airflow:3.3.0-python3.12

USER root
RUN install -d -o airflow -g root /opt/pipeline /opt/platform /opt/platform/dbt /opt/platform/report
USER airflow

COPY requirements.txt /opt/platform/
RUN python -m venv /opt/pipeline \
    && /opt/pipeline/bin/pip install --no-cache-dir -r /opt/platform/requirements.txt

COPY --chown=airflow:root dbt/dbt_project.yml dbt/packages.yml dbt/package-lock.yml dbt/profiles.yml /opt/platform/dbt/
RUN cd /opt/platform/dbt && /opt/pipeline/bin/dbt deps

COPY --chown=airflow:root dbt /opt/platform/dbt
RUN cd /opt/platform/dbt && /opt/pipeline/bin/dbt parse --profiles-dir .

COPY --chown=airflow:root ingestion /opt/platform/ingestion
COPY --chown=airflow:root tools /opt/platform/tools
COPY --chown=airflow:root report /opt/platform/report
COPY --chown=airflow:root evals /opt/platform/evals
COPY --chown=airflow:root kb /opt/platform/kb
COPY --chown=airflow:root migration /opt/platform/migration
COPY --chown=airflow:root ops/maintenance /opt/platform/ops/maintenance
COPY --chown=airflow:root snowflake/semantic /opt/platform/snowflake/semantic
COPY --chown=airflow:root supabase/migrations /opt/platform/supabase/migrations

COPY --chown=airflow:root airflow/dags /opt/airflow/dags
COPY --chown=airflow:root airflow/plugins airflow/alert_text.py /opt/airflow/plugins/

ARG PLATFORM_COMMIT
ENV PLATFORM_COMMIT=${PLATFORM_COMMIT}
