"""
Validation engine — pure pandas comparison logic.

Given two DataFrames (report_df, odoo_df) and a config, produces a
ValidationResult with a structured diff and an Excel artifact path.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import PatternFill, Font, Alignment


# Excel highlight colors
FILL_MISMATCH = PatternFill("solid", fgColor="FFE5B4")  # peach
FILL_MISSING = PatternFill("solid", fgColor="FFB3B3")   # red-ish
FILL_EXTRA = PatternFill("solid", fgColor="FFF2A8")     # yellow
FILL_HEADER = PatternFill("solid", fgColor="1F2937")
FONT_HEADER = Font(color="FFFFFF", bold=True)


@dataclass
class ValidationResult:
    status: str  # "pass" | "fail"
    rows_compared: int = 0
    mismatches: int = 0
    missing_in_report: int = 0
    extra_in_report: int = 0
    mismatched_cells: list = field(default_factory=list)  # [{row_key, column, report_value, odoo_value}]
    missing_rows: list = field(default_factory=list)      # rows in odoo but not in report
    extra_rows: list = field(default_factory=list)        # rows in report but not in odoo
    artifact_path: Optional[str] = None
    notes: list = field(default_factory=list)


def _normalize(df: pd.DataFrame, fields: list) -> pd.DataFrame:
    """Restrict to the configured fields, in a stable order, with stable types."""
    available = [f for f in fields if f in df.columns]
    out = df.loc[:, available].copy()
    # strip whitespace on string cols
    for col in out.columns:
        if out[col].dtype == object:
            out[col] = out[col].astype(str).str.strip()
    return out


def compare_exact(report_df: pd.DataFrame, odoo_df: pd.DataFrame, config: dict) -> ValidationResult:
    """Row-by-row, column-by-column comparison keyed on config['key_columns']."""
    fields = config["fields"]
    key_cols = config.get("key_columns") or [fields[0]]
    tolerances = config.get("tolerances", {})

    rdf = _normalize(report_df, fields).set_index(key_cols, drop=False)
    odf = _normalize(odoo_df, fields).set_index(key_cols, drop=False)

    report_keys = set(rdf.index)
    odoo_keys = set(odf.index)

    missing_keys = odoo_keys - report_keys  # in odoo, not in report
    extra_keys = report_keys - odoo_keys    # in report, not in odoo
    common_keys = report_keys & odoo_keys

    result = ValidationResult(status="pass")
    result.rows_compared = len(common_keys) + len(missing_keys) + len(extra_keys)
    result.missing_in_report = len(missing_keys)
    result.extra_in_report = len(extra_keys)

    for k in missing_keys:
        result.missing_rows.append(odf.loc[k].to_dict() if not isinstance(odf.loc[k], pd.DataFrame) else odf.loc[k].iloc[0].to_dict())
    for k in extra_keys:
        result.extra_rows.append(rdf.loc[k].to_dict() if not isinstance(rdf.loc[k], pd.DataFrame) else rdf.loc[k].iloc[0].to_dict())

    # Cell-level diff on common keys
    compare_cols = [c for c in fields if c not in key_cols]
    for k in common_keys:
        r_row = rdf.loc[k]
        o_row = odf.loc[k]
        if isinstance(r_row, pd.DataFrame):
            r_row = r_row.iloc[0]
        if isinstance(o_row, pd.DataFrame):
            o_row = o_row.iloc[0]
        for col in compare_cols:
            r_val = r_row.get(col)
            o_val = o_row.get(col)
            if _values_differ(r_val, o_val, tolerances.get(col)):
                result.mismatches += 1
                result.mismatched_cells.append({
                    "row_key": str(k),
                    "column": col,
                    "report_value": _safe(r_val),
                    "odoo_value": _safe(o_val),
                })

    if result.mismatches or result.missing_in_report or result.extra_in_report:
        result.status = "fail"

    return result


def compare_aggregated(report_df: pd.DataFrame, odoo_df: pd.DataFrame, config: dict) -> ValidationResult:
    """Validate totals and aggregations on configured numeric columns."""
    fields = config["fields"]
    agg_cols = config.get("aggregate_columns") or [
        c for c in fields if pd.api.types.is_numeric_dtype(odoo_df[c])
    ]
    tolerances = config.get("tolerances", {})

    result = ValidationResult(status="pass")
    result.rows_compared = max(len(report_df), len(odoo_df))

    for col in agg_cols:
        if col not in report_df.columns or col not in odoo_df.columns:
            continue
        r_total = float(pd.to_numeric(report_df[col], errors="coerce").sum())
        o_total = float(pd.to_numeric(odoo_df[col], errors="coerce").sum())
        tol = float(tolerances.get(col, 0.01))
        if abs(r_total - o_total) > tol:
            result.mismatches += 1
            result.mismatched_cells.append({
                "row_key": "TOTAL",
                "column": col,
                "report_value": round(r_total, 2),
                "odoo_value": round(o_total, 2),
            })

    if result.mismatches:
        result.status = "fail"
    return result


def _values_differ(a, b, tolerance) -> bool:
    if a is None and b is None:
        return False
    # numeric tolerance path
    try:
        af = float(a)
        bf = float(b)
        tol = float(tolerance) if tolerance is not None else 0.0
        return abs(af - bf) > tol
    except (TypeError, ValueError):
        pass
    return str(a) != str(b)


def _safe(v):
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat()
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, (int, float, str, bool)) or v is None:
        return v
    return str(v)


def run_validation(report_df: pd.DataFrame, odoo_df: pd.DataFrame, config: dict) -> ValidationResult:
    vtype = config.get("validation_type", "exact_match")
    if vtype == "exact_match":
        return compare_exact(report_df, odoo_df, config)
    if vtype == "aggregated":
        return compare_aggregated(report_df, odoo_df, config)
    # default fallback
    return compare_exact(report_df, odoo_df, config)


def write_mismatch_workbook(result: ValidationResult, config: dict, output_path: Path) -> Path:
    """Generate a colour-coded Excel mismatch report."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    # Sheet 1: Summary
    ws = wb.active
    ws.title = "Summary"
    summary_rows = [
        ("Report", config.get("report_name", "")),
        ("Validation type", config.get("validation_type", "")),
        ("Status", result.status.upper()),
        ("Rows compared", result.rows_compared),
        ("Mismatched cells", result.mismatches),
        ("Missing in report", result.missing_in_report),
        ("Extra in report", result.extra_in_report),
    ]
    for i, (label, value) in enumerate(summary_rows, start=1):
        ws.cell(row=i, column=1, value=label).font = Font(bold=True)
        ws.cell(row=i, column=2, value=value)
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 32

    # Sheet 2: Mismatched cells
    ws2 = wb.create_sheet("Mismatches")
    headers = ["Row key", "Column", "Report value", "Odoo value"]
    for col_idx, h in enumerate(headers, start=1):
        c = ws2.cell(row=1, column=col_idx, value=h)
        c.fill = FILL_HEADER
        c.font = FONT_HEADER
    for i, m in enumerate(result.mismatched_cells, start=2):
        ws2.cell(row=i, column=1, value=m["row_key"])
        ws2.cell(row=i, column=2, value=m["column"])
        ws2.cell(row=i, column=3, value=str(m["report_value"])).fill = FILL_MISMATCH
        ws2.cell(row=i, column=4, value=str(m["odoo_value"])).fill = FILL_MISMATCH
    for col in "ABCD":
        ws2.column_dimensions[col].width = 22

    # Sheet 3: Missing in report
    ws3 = wb.create_sheet("Missing")
    if result.missing_rows:
        cols = list(result.missing_rows[0].keys())
        for col_idx, h in enumerate(cols, start=1):
            c = ws3.cell(row=1, column=col_idx, value=h)
            c.fill = FILL_HEADER
            c.font = FONT_HEADER
        for i, row in enumerate(result.missing_rows, start=2):
            for col_idx, h in enumerate(cols, start=1):
                cell = ws3.cell(row=i, column=col_idx, value=str(row.get(h, "")))
                cell.fill = FILL_MISSING
        for col_idx in range(1, len(cols) + 1):
            ws3.column_dimensions[ws3.cell(row=1, column=col_idx).column_letter].width = 22
    else:
        ws3.cell(row=1, column=1, value="(no rows missing from report)")

    # Sheet 4: Extra in report
    ws4 = wb.create_sheet("Extra")
    if result.extra_rows:
        cols = list(result.extra_rows[0].keys())
        for col_idx, h in enumerate(cols, start=1):
            c = ws4.cell(row=1, column=col_idx, value=h)
            c.fill = FILL_HEADER
            c.font = FONT_HEADER
        for i, row in enumerate(result.extra_rows, start=2):
            for col_idx, h in enumerate(cols, start=1):
                cell = ws4.cell(row=i, column=col_idx, value=str(row.get(h, "")))
                cell.fill = FILL_EXTRA
        for col_idx in range(1, len(cols) + 1):
            ws4.column_dimensions[ws4.cell(row=1, column=col_idx).column_letter].width = 22
    else:
        ws4.cell(row=1, column=1, value="(no extra rows in report)")

    wb.save(output_path)
    return output_path
