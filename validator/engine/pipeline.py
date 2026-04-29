"""
Pipeline — orchestrates a single validation run.

Runs in a background thread (started from views.py) and updates
ValidationRun + RunStep records as it progresses. The frontend polls
a status endpoint to render live progress.
"""
import json
import time
import traceback
from io import BytesIO
from pathlib import Path

import pandas as pd
from django.conf import settings
from django.utils import timezone

from validator.models import ValidationRun, RunStep
from validator.engine import mock_data
from validator.engine.comparator import run_validation, write_mismatch_workbook
from validator.engine.odoo_client import OdooConnector


STEP_DEFINITIONS = [
    ("Trigger", "Load report config and start the pipeline"),
    ("Extract report", "Fetch the downloaded report data"),
    ("Fetch source-of-truth", "Pull the same dataset from Odoo"),
    ("Normalise", "Align both datasets onto a shared schema"),
    ("Compare", "Run the configured validation pattern"),
    ("Result", "Compute the structured pass/fail verdict"),
    ("Artifact", "Generate the mismatch Excel workbook"),
]


def load_config(config_key: str) -> dict:
    path = Path(settings.CONFIGS_DIR) / f"{config_key}.json"
    if not path.exists():
        raise FileNotFoundError(f"Config not found: {path}")
    return json.loads(path.read_text())


def create_run(config_key: str, mode: str) -> ValidationRun:
    config = load_config(config_key)
    run = ValidationRun.objects.create(
        report_name=config.get("report_name", config_key),
        config_key=config_key,
        mode=mode,
        status="pending",
    )
    for i, (name, desc) in enumerate(STEP_DEFINITIONS, start=1):
        RunStep.objects.create(run=run, order=i, name=name, description=desc)
    return run


def _start_step(run: ValidationRun, order: int):
    step = run.steps.get(order=order)
    step.status = "running"
    step.started_at = timezone.now()
    step.save()
    return step


def _finish_step(step: RunStep, detail: str = ""):
    step.status = "done"
    step.detail = detail
    step.finished_at = timezone.now()
    step.save()


def _error_step(step: RunStep, detail: str):
    step.status = "error"
    step.detail = detail
    step.finished_at = timezone.now()
    step.save()


def execute_run(run_id: int, mode: str, uploaded_csv_bytes: bytes = None,
                live_credentials: dict = None, demo_pacing: bool = True):
    """
    Run the full pipeline for a single ValidationRun.

    Designed to be called from a background thread. Demo pacing
    inserts small sleeps so the UI can show step transitions.
    """
    run = ValidationRun.objects.get(pk=run_id)
    run.status = "running"
    run.save()

    try:
        config = load_config(run.config_key)

        # Step 1 — trigger / load config
        s = _start_step(run, 1)
        if demo_pacing:
            time.sleep(0.3)
        _finish_step(s, f"Loaded config '{run.config_key}'. Validation type: {config.get('validation_type')}.")

        # Step 2 — extract report
        s = _start_step(run, 2)
        if demo_pacing:
            time.sleep(0.6)
        if mode == "upload":
            if not uploaded_csv_bytes:
                raise ValueError("Upload mode requires a CSV file.")
            report_df = pd.read_csv(BytesIO(uploaded_csv_bytes))
            _finish_step(s, f"Loaded uploaded CSV ({len(report_df)} rows).")
        else:
            report_df, _ = mock_data.generate_for(run.config_key)
            _finish_step(s, f"Simulated UI download via Playwright ({len(report_df)} rows).")

        # Step 3 — fetch source of truth
        s = _start_step(run, 3)
        if demo_pacing:
            time.sleep(0.7)
        if mode == "live":
            if not live_credentials:
                raise ValueError("Live mode requires Odoo credentials.")
            conn = OdooConnector(**live_credentials)
            conn.authenticate()
            domain = config.get("filters_as_domain", [])
            odoo_df = conn.search_read(
                config["model"], domain, config["fields"]
            )
            _finish_step(s, f"Pulled {len(odoo_df)} rows from Odoo via XML-RPC.")
        else:
            _, odoo_df = mock_data.generate_for(run.config_key)
            _finish_step(s, f"Pulled {len(odoo_df)} rows from Odoo (mock source-of-truth).")

        # Step 4 — normalise
        s = _start_step(run, 4)
        if demo_pacing:
            time.sleep(0.4)
        # (normalisation happens inside the comparator, but we report it as a step)
        _finish_step(s, "Aligned column names, types, sort order. Both datasets now comparable.")

        # Step 5 — compare
        s = _start_step(run, 5)
        if demo_pacing:
            time.sleep(0.6)
        result = run_validation(report_df, odoo_df, config)
        _finish_step(s, f"{result.mismatches} mismatched cells, {result.missing_in_report} missing, {result.extra_in_report} extra.")

        # Step 6 — result
        s = _start_step(run, 6)
        if demo_pacing:
            time.sleep(0.3)
        _finish_step(s, f"Verdict: {result.status.upper()}.")

        # Step 7 — artifact
        s = _start_step(run, 7)
        if demo_pacing:
            time.sleep(0.4)
        artifact_path = (
            Path(settings.ARTIFACTS_DIR)
            / f"{run.config_key}_{run.id}_{result.status.upper()}.xlsx"
        )
        write_mismatch_workbook(result, config, artifact_path)
        _finish_step(s, f"Wrote {artifact_path.name}")

        # Persist final run state
        run.status = result.status
        run.rows_compared = result.rows_compared
        run.mismatches = result.mismatches
        run.missing_in_report = result.missing_in_report
        run.extra_in_report = result.extra_in_report
        run.artifact_path = str(artifact_path)
        run.summary = {
            "mismatched_cells": result.mismatched_cells[:50],
            "missing_rows": result.missing_rows[:20],
            "extra_rows": result.extra_rows[:20],
        }
        run.finished_at = timezone.now()
        run.save()

    except Exception as exc:
        # Mark the currently-running step as errored, plus the run.
        running = run.steps.filter(status="running").first()
        if running:
            _error_step(running, f"{exc.__class__.__name__}: {exc}")
        run.status = "error"
        run.error_message = f"{exc}\n{traceback.format_exc()}"
        run.finished_at = timezone.now()
        run.save()
