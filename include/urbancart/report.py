"""
UrbanCart daily sales pipeline (Week 3).

Every day at 06:00 Tashkent time, load yesterday's POS files into the warehouse, check the data
quality, publish the mart and write the daily report. Requirements: TASKS.md, T8-T10.

Tasks:   [wait_for_sales, create_tables] >> load_sales >> check_quality >> build_daily_summary >> write_report
"""
from __future__ import annotations

import datetime as dt

import pendulum
from airflow.exceptions import AirflowFailException
from airflow.providers.standard.sensors.python import PythonSensor
from airflow.sdk import DAG, Variable, task


def _business_date(logical_date) -> dt.date:
    return (
        pendulum.instance(logical_date).in_timezone("Asia/Tashkent").date()
        - dt.timedelta(days=1)
    )


def _get_conn():
    from airflow.providers.postgres.hooks.postgres import PostgresHook

    return PostgresHook(postgres_conn_id="urbancart_dw").get_conn()


def _wait_for_sales(logical_date=None, **context) -> bool:
    from urbancart import files

    bdate = _business_date(logical_date)
    landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
    min_share = float(Variable.get("urbancart_min_store_share", default="0.8"))
    return files.sales_ready(landing_dir, bdate, min_share)


with DAG(
    dag_id="urbancart_daily",
    schedule="0 6 * * *",
    start_date=pendulum.datetime(2026, 12, 2, tz="Asia/Tashkent"),
    end_date=pendulum.datetime(2026, 12, 15, 6, 0, tz="Asia/Tashkent"),
    catchup=True,
    max_active_runs=1,
    default_args={
        "owner": "data-team",
        "retries": 2,
        "retry_delay": dt.timedelta(minutes=5),
    },
    tags=["urbancart"],
) as dag:
    wait_for_sales = PythonSensor(
        task_id="wait_for_sales",
        python_callable=_wait_for_sales,
        mode="reschedule",
        poke_interval=dt.timedelta(minutes=10),
        timeout=dt.timedelta(hours=3),
    )

    @task(task_id="create_tables")
    def create_tables_task() -> None:
        from urbancart import warehouse

        conn = _get_conn()
        try:
            warehouse.create_tables(conn)
        finally:
            conn.close()

    @task(task_id="load_sales")
    def load_sales_task(logical_date=None) -> dict:
        from urbancart import files, transform, warehouse

        bdate = _business_date(logical_date)
        landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")

        expected = set(files.expected_stores(landing_dir, bdate))
        found = files.list_sales_files(landing_dir, bdate)
        catalog = transform.load_catalog(landing_dir)

        batches = {
            store_id: transform.read_sales_file(path, bdate, catalog)
            for store_id, path in sorted(found.items())
            if store_id in expected
        }

        conn = _get_conn()
        try:
            warehouse.load_sales(conn, bdate, batches)
        finally:
            conn.close()

        return {
            "business_date": bdate.isoformat(),
            "stores": len(batches),
            "rows_loaded": sum(len(batch.rows) for batch in batches.values()),
        }

    @task(task_id="check_quality", retries=0)
    def check_quality_task(logical_date=None) -> list[str]:
        from urbancart import warehouse

        bdate = _business_date(logical_date)
        max_reject_rate = float(Variable.get("urbancart_max_reject_rate", default="0.05"))

        conn = _get_conn()
        try:
            problems = warehouse.check_quality(conn, bdate, max_reject_rate)
        finally:
            conn.close()

        if problems:
            raise AirflowFailException(
                f"Data quality check failed for {bdate.isoformat()}: {', '.join(problems)}"
            )
        return problems

    @task(task_id="build_daily_summary")
    def build_daily_summary_task(logical_date=None) -> None:
        from urbancart import warehouse

        bdate = _business_date(logical_date)
        conn = _get_conn()
        try:
            warehouse.build_daily_summary(conn, bdate)
        finally:
            conn.close()

    @task(task_id="write_report")
    def write_report_task(logical_date=None) -> str:
        import json
        from pathlib import Path

        from urbancart import files, report

        bdate = _business_date(logical_date)
        landing_dir = Variable.get("urbancart_landing_dir", default="/opt/airflow/data/landing")
        reports_dir = Variable.get("urbancart_reports_dir", default="/opt/airflow/reports")

        expected = files.expected_stores(landing_dir, bdate)
        found = files.list_sales_files(landing_dir, bdate)

        conn = _get_conn()
        try:
            data = report.build_report(conn, bdate, expected, found)
        finally:
            conn.close()

        out_path = Path(reports_dir) / f"{bdate.isoformat()}.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return str(out_path)

    t_create_tables = create_tables_task()
    t_load_sales = load_sales_task()
    t_check_quality = check_quality_task()
    t_build_daily_summary = build_daily_summary_task()
    t_write_report = write_report_task()

    [wait_for_sales, t_create_tables] >> t_load_sales >> t_check_quality >> t_build_daily_summary >> t_write_report
