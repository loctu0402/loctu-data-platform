import os

from google.cloud import bigquery


def connect():
    return bigquery.Client(project=os.environ["GCP_PROJECT_ID"])


def scalar(conn, sql):
    return next(iter(conn.query(sql).result()))[0]


def frame(conn, sql):
    return conn.query(sql).to_dataframe()
