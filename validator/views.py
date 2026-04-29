"""
Views for the Odoo Validator demo.

Routes:
  /                       — dashboard (config list, run history)
  /run/                    — POST: kick off a validation run (returns run_id JSON)
  /run/<id>/               — run detail page (shows live progress + result)
  /run/<id>/status/        — JSON: live status payload (polled by the detail page)
  /run/<id>/artifact/      — download the mismatch Excel
  /sample-csv/<key>/       — download a sample 'report' CSV (for upload-mode demos)
"""
import json
import threading
from pathlib import Path

from django.conf import settings
from django.http import (
    JsonResponse, HttpResponse, HttpResponseBadRequest, FileResponse, Http404,
)
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_GET

from validator.models import ValidationRun, RunStep
from validator.engine import pipeline, mock_data


def _list_configs():
    """Return all configs as a list of dicts for the dashboard."""
    configs = []
    for path in sorted(Path(settings.CONFIGS_DIR).glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except Exception:
            continue
        configs.append({
            "key": path.stem,
            "name": data.get("report_name", path.stem),
            "model": data.get("model", ""),
            "validation_type": data.get("validation_type", "exact_match"),
            "fields": data.get("fields", []),
        })
    return configs


def dashboard(request):
    configs = _list_configs()
    runs = ValidationRun.objects.all()[:25]
    # totals for the summary banner
    totals = {
        "configs": len(configs),
        "runs": ValidationRun.objects.count(),
        "passed": ValidationRun.objects.filter(status="pass").count(),
        "failed": ValidationRun.objects.filter(status="fail").count(),
    }
    return render(request, "validator/dashboard.html", {
        "configs": configs,
        "runs": runs,
        "totals": totals,
    })


@csrf_exempt
@require_http_methods(["POST"])
def run_create(request):
    """Kick off a validation run. Returns JSON with the new run_id."""
    config_key = request.POST.get("config_key")
    mode = request.POST.get("mode", "mock")

    if not config_key:
        return HttpResponseBadRequest("config_key required")
    if mode not in ("mock", "upload", "live"):
        return HttpResponseBadRequest("invalid mode")

    config_path = Path(settings.CONFIGS_DIR) / f"{config_key}.json"
    if not config_path.exists():
        return HttpResponseBadRequest(f"unknown config: {config_key}")

    uploaded_csv_bytes = None
    live_credentials = None

    if mode == "upload":
        f = request.FILES.get("report_csv")
        if not f:
            return HttpResponseBadRequest("CSV upload required for 'upload' mode")
        uploaded_csv_bytes = f.read()

    if mode == "live":
        url = request.POST.get("odoo_url", "").strip()
        db = request.POST.get("odoo_db", "").strip()
        user = request.POST.get("odoo_user", "").strip()
        pw = request.POST.get("odoo_password", "").strip()
        if not all([url, db, user, pw]):
            return HttpResponseBadRequest("All Odoo credential fields required for 'live' mode")
        live_credentials = {"url": url, "db": db, "username": user, "password": pw}

    run = pipeline.create_run(config_key, mode)

    # Background thread so the request returns immediately.
    t = threading.Thread(
        target=pipeline.execute_run,
        args=(run.id, mode),
        kwargs={
            "uploaded_csv_bytes": uploaded_csv_bytes,
            "live_credentials": live_credentials,
            "demo_pacing": True,
        },
        daemon=True,
    )
    t.start()

    return JsonResponse({
        "run_id": run.id,
        "redirect": reverse("run_detail", args=[run.id]),
    })


def run_detail(request, run_id: int):
    run = get_object_or_404(ValidationRun, pk=run_id)
    return render(request, "validator/run_detail.html", {"run": run})


@require_GET
def run_status(request, run_id: int):
    run = get_object_or_404(ValidationRun, pk=run_id)
    steps = [{
        "order": s.order,
        "name": s.name,
        "description": s.description,
        "status": s.status,
        "detail": s.detail,
    } for s in run.steps.all()]
    return JsonResponse({
        "id": run.id,
        "report_name": run.report_name,
        "config_key": run.config_key,
        "mode": run.mode,
        "status": run.status,
        "rows_compared": run.rows_compared,
        "mismatches": run.mismatches,
        "missing_in_report": run.missing_in_report,
        "extra_in_report": run.extra_in_report,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "duration_ms": run.duration_ms,
        "summary": run.summary,
        "error_message": run.error_message,
        "steps": steps,
        "has_artifact": bool(run.artifact_path),
    })


def run_artifact(request, run_id: int):
    run = get_object_or_404(ValidationRun, pk=run_id)
    if not run.artifact_path:
        raise Http404("No artifact for this run")
    p = Path(run.artifact_path)
    if not p.exists():
        raise Http404("Artifact missing on disk")
    return FileResponse(p.open("rb"), as_attachment=True, filename=p.name)


def sample_csv(request, config_key: str):
    """
    Convenience download — gives the user a sample 'report' CSV they can
    re-upload via the 'upload' mode. Useful for demoing without having
    a real export at hand.
    """
    if config_key not in mock_data.GENERATORS:
        raise Http404("Unknown config")
    report_df, _ = mock_data.generate_for(config_key)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{config_key}_sample.csv"'
    report_df.to_csv(response, index=False)
    return response
