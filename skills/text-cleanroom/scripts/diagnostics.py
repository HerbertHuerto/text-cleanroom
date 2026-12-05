"""Allowlisted remediation; never echo provider bodies, paths or credentials."""

MESSAGES = {
    "settings evidence is future-dated or older than 24 hours":
        ("stale_settings_evidence", "Recheck actual settings and record their real observation time; or explicitly use the unverified local workflow."),
    "selected project API credential is unavailable or unsupported":
        ("missing_project_api_credential", "Supply an authorized project credential through the named environment variable; or explicitly use the unverified local workflow."),
    "returned model differs; pin that exact model before retrying":
        ("model_snapshot_mismatch", "Check the documented snapshot and select that exact model; do not disable the guard."),
    "provider project ID is missing or differs from the selected route":
        ("project_scope_mismatch", "Check the selected project and its response metadata; do not accept a missing scope echo."),
    "organization watermark setting must have been observed OFF":
        ("organization_not_observed_off", "Inspect the authorized organization settings; no setting is changed automatically."),
    "project watermark setting must be OFF or inherited":
        ("project_not_observed_off", "Inspect the authorized project settings; no setting is changed automatically."),
    "output directory already exists; originals are never overwritten":
        ("output_already_exists", "Choose a new run directory; do not delete or overwrite the earlier run."),
    "reconstruction supports at most 4 KiB of selected prose":
        ("passage_too_large", "Select a coherent passage of at most 4 KiB UTF-8; input is never silently truncated."),
}


def safe_diagnostic(exc):
    code, remediation = MESSAGES.get(str(exc), (
        "request_or_input_failed", "Check the input schema, selected route and private run artifacts; no automatic retry or fallback occurred."))
    return {"error_code": code, "remediation": remediation}
