"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report

The real work is in the `urbancart` package (include/). This file only says what runs, when and in
which order. `urbancart` and the Postgres hook are imported inside the tasks, because the scheduler
re-reads this file every 30 seconds.
"""
from __future__ import annotations

from contextlib import closing
from datetime import timedelta

import pendulum
from airflow.exceptions import AirflowFailException
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import DAG, Variable, task

TZ = "Asia/Tashkent"


# ---------------------------------------------------------------- helpers, called only inside tasks
def get_business_date(logical_date):
    """The run of 6 December 06:00 loads business day 5 December."""
    return logical_date.astimezone(pendulum.timezone(TZ)).date() - timedelta(days=1)


def get_landing_dir():
    return Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")


def connect():
    """A warehouse connection. `with closing(connect()) as conn:` closes it at the end."""
    from airflow.providers.postgres.hooks.postgres import PostgresHook

    return closing(PostgresHook(postgres_conn_id="urbancart_dw").get_conn())


def sales_have_arrived(logical_date):
    """The sensor's question: True = go on, False = ask again in 10 minutes."""
    from urbancart import files

    min_share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    return files.sales_ready(get_landing_dir(), get_business_date(logical_date), min_share)


# ---------------------------------------------------------------- the DAG
with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",  # 06:00 in the time zone of start_date
    start_date=pendulum.datetime(2026, 12, 2, tz=TZ),
    end_date=pendulum.datetime(2026, 12, 15, 6, tz=TZ),
    catchup=True,
    max_active_runs=1,
    default_args={"owner": "data-team", "retries": 2, "retry_delay": timedelta(minutes=5)},
    tags=["urbancart"],
):
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=sales_have_arrived,
        mode="reschedule",  # free the worker slot between two checks
        poke_interval=timedelta(minutes=10),
        timeout=timedelta(hours=3),
    )

    @task
    def create_tables():
        from urbancart import warehouse

        with connect() as conn:
            warehouse.create_tables(conn)

    @task
    def load_sales(logical_date=None):
        from urbancart import files, transform, warehouse

        landing_dir = get_landing_dir()
        business_date = get_business_date(logical_date)
        expected = files.expected_stores(landing_dir, business_date)
        catalog = transform.load_catalog(landing_dir)

        batches = {}
        for store_id, path in files.list_sales_files(landing_dir, business_date).items():
            if store_id in expected:
                batches[store_id] = transform.read_sales_file(path, business_date, catalog)

        with connect() as conn:
            warehouse.load_sales(conn, business_date, batches)

        return {
            "business_date": business_date.isoformat(),
            "stores": len(batches),
            "rows_loaded": sum(len(batch.rows) for batch in batches.values()),
        }

    @task
    def check_quality(logical_date=None):
        from urbancart import warehouse

        business_date = get_business_date(logical_date)
        max_reject_rate = float(Variable.get("urbancart_max_reject_rate", default="0.05"))
        with connect() as conn:
            problems = warehouse.check_quality(conn, business_date, max_reject_rate)
        if problems:
            # AirflowFailException = fail now, without retries: bad data stays bad.
            raise AirflowFailException(f"Quality check failed for {business_date}: {', '.join(problems)}")

    @task
    def build_daily_summary(logical_date=None):
        from urbancart import warehouse

        with connect() as conn:
            warehouse.build_daily_summary(conn, get_business_date(logical_date))

    @task
    def write_report(logical_date=None):
        import json
        from pathlib import Path

        from urbancart import files, report

        landing_dir = get_landing_dir()
        business_date = get_business_date(logical_date)
        with connect() as conn:
            result = report.build_report(
                conn,
                business_date,
                files.expected_stores(landing_dir, business_date),
                files.list_sales_files(landing_dir, business_date),
            )

        reports_dir = Path(Variable.get("urbancart_reports_dir", default="/opt/airflow/reports"))
        reports_dir.mkdir(parents=True, exist_ok=True)
        path = reports_dir / f"{business_date.isoformat()}.json"
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    (
        [wait_for_sales, create_tables()]
        >> load_sales()
        >> check_quality()
        >> build_daily_summary()
        >> write_report()
    )
