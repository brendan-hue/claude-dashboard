#!/usr/bin/env python3
"""
Claude Automations Dashboard
A config-driven local web dashboard for managing and monitoring Claude-built automations.
Configure your automations in automations.json, then run: python3 server.py
"""

import glob
import http.server
import json
import os
import re
import subprocess
import urllib.parse
from datetime import datetime, timedelta

DASHBOARD_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(DASHBOARD_DIR, "automations.json")
DETAIL_VIEWS_DIR = os.path.join(DASHBOARD_DIR, "detail-views")


def load_config():
    """Load the dashboard configuration from automations.json."""
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading {CONFIG_PATH}: {e}")
        return {"dashboard": {"title": "Claude Projects", "port": 5111}, "automations": [], "sections": {}, "section_order": []}


def save_config(config):
    """Save the dashboard configuration to automations.json."""
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)


def expand_path(p):
    """Expand ~ and env vars in a path."""
    if not p:
        return p
    return os.path.expandvars(os.path.expanduser(p))


# ---------------------------------------------------------------------------
# Log reading
# ---------------------------------------------------------------------------

def read_log_lines(log_dir, days=7, max_lines=200):
    """Read recent log lines from daily log files."""
    log_dir = expand_path(log_dir)
    lines = []
    if not os.path.isdir(log_dir):
        return lines
    for i in range(days):
        date = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
        log_file = os.path.join(log_dir, f"{date}.log")
        if os.path.exists(log_file):
            with open(log_file) as f:
                lines.extend(f.readlines())
    lines.reverse()
    return lines[:max_lines]


def read_build_logs(log_dir, prefix="build-", max_files=30):
    """Read build-style log files (build-YYYY-MM-DD*.log)."""
    log_dir = expand_path(log_dir)
    if not os.path.isdir(log_dir):
        return [], [], "Never", 0
    log_files = sorted(
        [f for f in os.listdir(log_dir) if f.startswith(prefix)],
        reverse=True,
    )
    builds_completed = 0
    errors = []
    all_logs = []
    last_run = "Never"
    for fname in log_files[:max_files]:
        fpath = os.path.join(log_dir, fname)
        try:
            with open(fpath) as f:
                content = f.read()
            all_logs.extend(content.splitlines())
            if "completed" in content.lower() or "success" in content.lower():
                builds_completed += 1
            if "[ERROR]" in content or "Error" in content:
                errors.append(fname)
        except Exception:
            pass
    if log_files:
        # Extract date from filename: prefix-YYYY-MM-DD*.log
        fname = log_files[0]
        last_run = fname.replace(prefix, "").replace(".log", "")
    return all_logs[:200], errors[:20], last_run, builds_completed


def read_scan_logs(log_dir, prefix="scan-", completed_marker="completed", days=14, max_lines=200):
    """Read scan-style daily log files."""
    log_dir = expand_path(log_dir)
    lines = read_log_lines(log_dir, days=days, max_lines=max_lines)
    scans_completed = []
    errors = []
    for line in lines:
        if completed_marker in line.lower():
            scans_completed.append(line.strip())
        elif "error" in line.lower():
            errors.append(line.strip())
    last_run = "Never"
    if scans_completed:
        m = re.search(r"completed at (.+?)(?:\s*===|$)", scans_completed[0], re.IGNORECASE)
        if m:
            last_run = m.group(1).strip()
    if last_run == "Never" and os.path.isdir(log_dir):
        log_files = sorted(
            [f for f in os.listdir(log_dir) if f.startswith(prefix)],
            reverse=True,
        )
        if log_files:
            last_run = log_files[0].replace(prefix, "").replace(".log", "")
    return lines, scans_completed, errors, last_run


# ---------------------------------------------------------------------------
# Status detection
# ---------------------------------------------------------------------------

def check_launchd(launchd_id):
    """Check if a launchd job is loaded."""
    if not launchd_id:
        return False
    try:
        result = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=5)
        return launchd_id in result.stdout
    except Exception:
        return False


def check_cron(cron_pattern):
    """Check if a cron job matching a pattern exists."""
    if not cron_pattern:
        return False
    try:
        result = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5)
        return cron_pattern in result.stdout
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Gather automation stats from config
# ---------------------------------------------------------------------------

def gather_automation_stats(auto):
    """Gather runtime stats for a single automation entry."""
    log_dir = auto.get("log_dir", "")
    log_prefix = auto.get("log_prefix", "build-")
    log_type = auto.get("log_type", "build")  # "build" or "scan"
    launchd_id = auto.get("launchd_id", "")
    cron_pattern = auto.get("cron_pattern", "")
    run_script = expand_path(auto.get("run_script", ""))
    manual_status = auto.get("status")  # allow override

    # Determine status
    if manual_status:
        status = manual_status
    elif launchd_id and check_launchd(launchd_id):
        status = "active"
    elif cron_pattern and check_cron(cron_pattern):
        status = "active"
    elif run_script and os.path.exists(run_script):
        status = "inactive"
    else:
        status = "manual"

    # Read logs
    builds_completed = 0
    errors = []
    last_run = auto.get("last_run", "Never")
    all_logs = []

    if log_dir:
        if log_type == "scan":
            all_logs, scans, errors, detected_last_run = read_scan_logs(
                log_dir, prefix=log_prefix
            )
            builds_completed = len(scans)
            if detected_last_run != "Never":
                last_run = detected_last_run
        else:
            all_logs, errors, detected_last_run, builds_completed = read_build_logs(
                log_dir, prefix=log_prefix
            )
            if detected_last_run != "Never":
                last_run = detected_last_run

    return {
        "id": auto["id"],
        "name": auto["name"],
        "description": auto.get("description", ""),
        "section": auto.get("section", "other"),
        "status": status,
        "last_run": last_run,
        "enrollments_count": builds_completed,
        "errors_count": len(errors),
        "stat1_label": auto.get("stat1_label", "Builds"),
        "schedule": auto.get("schedule", ""),
        "data_sources": auto.get("data_sources", []),
        "links": auto.get("links", {}),
        "recent_errors": errors,
        "all_logs": all_logs,
        "builds_completed": builds_completed,
        "run_script": run_script,
        "detail_view": auto.get("detail_view", ""),
        "log_dir": log_dir,
        "log_prefix": log_prefix,
        "launchd_id": launchd_id,
    }


def gather_all_stats(config):
    """Gather stats for all automations in the config."""
    results = []
    for auto in config.get("automations", []):
        results.append(gather_automation_stats(auto))
    return results


# ---------------------------------------------------------------------------
# CSS - Vitable branding
# ---------------------------------------------------------------------------

CSS = """
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=DM+Serif+Display&display=swap');
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body {
        font-family: 'DM Sans', -apple-system, BlinkMacSystemFont, sans-serif;
        background: #f9f4ed;
        color: #262626;
        min-height: 100vh;
    }
    header {
        background: #003c32;
        padding: 24px 32px;
    }
    .header-top {
        display: flex;
        align-items: center;
        gap: 12px;
        margin-bottom: 8px;
    }
    .logo-mark svg { height: 24px; width: auto; }
    .logo-mark svg g { fill: #bff4c8; }
    header h1 {
        font-family: 'DM Serif Display', Georgia, serif;
        font-size: 26px;
        font-weight: 400;
        color: #f9f4ed;
        letter-spacing: -0.3px;
    }
    .subtitle {
        color: #bff4c8;
        margin-top: 4px;
        font-size: 14px;
    }
    main { padding: 32px; max-width: 1200px; margin: 0 auto; }
    .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 20px; }
    .card {
        background: #fff;
        border: 1px solid #e5e2de;
        border-radius: 12px;
        padding: 24px;
        text-decoration: none;
        color: inherit;
        transition: border-color 0.2s, transform 0.2s, box-shadow 0.2s;
        display: block;
        box-shadow: 0 1px 3px rgba(0,60,50,0.04);
    }
    .card:hover { border-color: #003c32; transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,60,50,0.1); }
    .card-header { display: flex; justify-content: space-between; align-items: center; }
    .card-header h2 { font-size: 18px; font-weight: 600; color: #003c32; }
    .card-header-right { display: flex; align-items: center; gap: 8px; }
    .card-run-btn {
        width: 30px; height: 30px; border-radius: 50%; border: 1.5px solid #003c32;
        background: #fff; color: #003c32; font-size: 12px; cursor: pointer;
        display: flex; align-items: center; justify-content: center;
        transition: background 0.2s, color 0.2s, transform 0.15s;
        padding: 0; line-height: 1; flex-shrink: 0;
    }
    .card-run-btn:hover { background: #003c32; color: #fff; transform: scale(1.1); }
    .card-run-btn.running { background: #FF5A24; border-color: #FF5A24; color: #fff; animation: pulse 1.2s infinite; pointer-events: none; }
    .card-run-btn.done { background: #22c55e; border-color: #22c55e; color: #fff; }
    .card-run-btn.error { background: #ef4444; border-color: #ef4444; color: #fff; }
    @keyframes pulse { 0%,100% { opacity: 1; } 50% { opacity: 0.5; } }
    .run-modal-overlay {
        display: none; position: fixed; inset: 0; background: rgba(0,60,50,0.45);
        z-index: 1000; align-items: center; justify-content: center;
    }
    .run-modal-overlay.visible { display: flex; }
    .run-modal {
        background: #fff; border-radius: 14px; width: 600px; max-width: 92vw;
        max-height: 80vh; display: flex; flex-direction: column;
        box-shadow: 0 20px 60px rgba(0,60,50,0.25); overflow: hidden;
    }
    .run-modal-header {
        display: flex; justify-content: space-between; align-items: center;
        padding: 20px 24px; border-bottom: 1px solid #e5e2de;
    }
    .run-modal-header h3 { font-family: 'DM Serif Display', serif; font-size: 18px; color: #003c32; margin: 0; }
    .run-modal-status { font-size: 12px; font-weight: 600; padding: 3px 10px; border-radius: 12px; color: #fff; }
    .run-modal-status.running { background: #FF5A24; }
    .run-modal-status.success { background: #22c55e; }
    .run-modal-status.error { background: #ef4444; }
    .run-modal-body { padding: 20px 24px; overflow-y: auto; flex: 1; }
    .run-modal-output {
        font-family: 'SFMono-Regular', 'Menlo', monospace; font-size: 13px; line-height: 1.6;
        white-space: pre-wrap; word-break: break-word; color: #262626; background: #f8f6f3;
        border-radius: 8px; padding: 16px; min-height: 60px; max-height: 50vh; overflow-y: auto;
    }
    .run-modal-footer {
        padding: 16px 24px; border-top: 1px solid #e5e2de; display: flex; justify-content: flex-end; gap: 10px;
    }
    .run-modal-footer button {
        padding: 8px 20px; border-radius: 8px; font-size: 14px; font-weight: 500; cursor: pointer;
        border: 1.5px solid #003c32; font-family: 'DM Sans', sans-serif;
    }
    .run-modal-close { background: #fff; color: #003c32; }
    .run-modal-close:hover { background: #f8f6f3; }
    .run-modal-reload { background: #003c32; color: #fff; border-color: #003c32; display: none; }
    .run-modal-reload:hover { background: #005a4a; }
    .status {
        font-size: 11px; font-weight: 600; padding: 3px 10px;
        border-radius: 12px; color: #fff; letter-spacing: 0.5px;
    }
    .card-desc { color: #262626b3; font-size: 14px; margin: 12px 0 16px; }
    .card-stats { display: flex; gap: 24px; }
    .stat { display: flex; flex-direction: column; }
    .stat-value { font-size: 20px; font-weight: 600; color: #003c32; }
    .stat-label { font-size: 12px; color: #26262699; margin-top: 2px; }
    .info-bar {
        display: flex; gap: 24px; align-items: center; flex-wrap: wrap;
        background: #fff; border: 1px solid #e5e2de; border-radius: 10px;
        padding: 16px 20px; margin-bottom: 28px;
    }
    .info-item { font-size: 14px; color: #262626; }
    .info-item strong { color: #26262699; }
    section { margin-bottom: 28px; }
    section h2 { font-size: 16px; font-weight: 600; color: #003c32; margin-bottom: 12px; }
    .dashboard-section { margin-bottom: 36px; }
    .dashboard-section > .cards { margin-top: 16px; }
    .section-heading {
        font-size: 14px; font-weight: 600; color: #266150;
        padding-bottom: 8px; border-bottom: 1px solid #e5e2de;
        text-transform: uppercase; letter-spacing: 0.5px;
        cursor: pointer; list-style: none;
        display: flex; align-items: center; gap: 8px; user-select: none;
    }
    .section-heading::-webkit-details-marker { display: none; }
    .section-heading::before {
        content: "\\25B6"; font-size: 10px; color: #3c8075; transition: transform 0.2s;
    }
    details[open] > .section-heading::before { transform: rotate(90deg); }
    .section-heading:hover { color: #003c32; }
    .tags { display: flex; flex-wrap: wrap; gap: 8px; }
    .tag {
        background: #003c321a; color: #003c32; font-size: 13px;
        padding: 4px 12px; border-radius: 6px; font-weight: 500;
    }
    .table-wrap { overflow-x: auto; }
    table {
        width: 100%; border-collapse: collapse;
        background: #fff; border: 1px solid #e5e2de; border-radius: 8px; overflow: hidden;
    }
    th {
        background: #f4eadb; color: #262626b3; font-size: 12px; font-weight: 600;
        text-align: left; padding: 10px 14px; text-transform: uppercase; letter-spacing: 0.5px;
    }
    td { padding: 10px 14px; font-size: 13px; border-top: 1px solid #e5e2de; color: #262626; }
    .log-box {
        background: #003c32; border: 1px solid #266150; border-radius: 8px;
        padding: 12px; max-height: 400px; overflow-y: auto;
        font-family: 'SF Mono', 'Menlo', 'Monaco', monospace;
    }
    .log-line { font-size: 12px; padding: 3px 0; line-height: 1.5; white-space: pre-wrap; word-break: break-all; }
    .log-info { color: #bff4c8; }
    .log-warn { color: #fff0bc; }
    .log-error { color: #f7634c; }
    .empty { color: #26262699; text-align: center; padding: 60px; font-size: 16px; }
    .how-it-works { display: flex; flex-direction: column; gap: 8px; }
    .step {
        display: flex; align-items: center; gap: 12px;
        background: #fff; border: 1px solid #e5e2de; border-radius: 8px;
        padding: 12px 16px; font-size: 14px; color: #262626;
    }
    .step-num {
        background: #003c32; color: #bff4c8; font-weight: 700; font-size: 13px;
        width: 28px; height: 28px; border-radius: 50%; display: flex;
        align-items: center; justify-content: center; flex-shrink: 0;
    }
    /* Detail page overrides */
    .back { color: #266150; text-decoration: none; font-size: 14px; display: inline-block; margin: 24px 32px 0; }
    .back:hover { text-decoration: underline; color: #003c32; }
    .header { padding: 16px 32px; }
    .header h1 { font-family: 'DM Serif Display', Georgia, serif; font-size: 28px; font-weight: 400; color: #003c32; }
    .stats-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(180px, 1fr)); gap: 16px; padding: 0 32px; margin: 20px 0; }
    .stat-card { background: #fff; border: 1px solid #e5e2de; border-radius: 10px; padding: 16px 20px; box-shadow: 0 1px 3px rgba(0,60,50,0.04); }
    .stat-card .stat-value { font-size: 24px; font-weight: 700; color: #003c32; }
    .stat-card .stat-label { font-size: 12px; color: #26262699; margin-top: 4px; }
    section { padding: 0 32px; }
    a[target="_blank"] { color: #266150; }
    a[target="_blank"]:hover { color: #003c32; }
    code { background: #f4eadb; color: #003c32; padding: 2px 6px; border-radius: 4px; font-size: 12px; }
    pre { background: #003c32 !important; color: #bff4c8 !important; }
    .add-project-btn {
        margin-top: 12px; padding: 8px 20px; border-radius: 8px; border: 1.5px solid #bff4c8;
        background: transparent; color: #bff4c8; font-family: 'DM Sans', sans-serif;
        font-size: 14px; font-weight: 600; cursor: pointer; transition: background 0.2s, color 0.2s;
    }
    .add-project-btn:hover { background: #bff4c8; color: #003c32; }
    .add-modal-overlay {
        display: none; position: fixed; inset: 0; background: rgba(0,60,50,0.45);
        z-index: 1000; align-items: center; justify-content: center;
    }
    .add-modal-overlay.visible { display: flex; }
    .add-modal {
        background: #fff; border-radius: 14px; width: 560px; max-width: 92vw;
        max-height: 90vh; overflow-y: auto;
        box-shadow: 0 20px 60px rgba(0,60,50,0.25);
    }
    .add-modal-header {
        padding: 24px 28px 0; display: flex; justify-content: space-between; align-items: center;
    }
    .add-modal-header h3 {
        font-family: 'DM Serif Display', serif; font-size: 22px; color: #003c32; margin: 0;
    }
    .add-modal-close {
        width: 32px; height: 32px; border-radius: 50%; border: none; background: #f4eadb;
        color: #262626; font-size: 18px; cursor: pointer; display: flex; align-items: center;
        justify-content: center; transition: background 0.2s;
    }
    .add-modal-close:hover { background: #e5e2de; }
    .add-modal-body { padding: 20px 28px 28px; }
    .form-group { margin-bottom: 16px; }
    .form-group label {
        display: block; font-size: 13px; font-weight: 600; color: #003c32;
        margin-bottom: 6px; letter-spacing: 0.3px;
    }
    .form-group input, .form-group textarea, .form-group select {
        width: 100%; padding: 10px 14px; border: 1.5px solid #e5e2de; border-radius: 8px;
        font-family: 'DM Sans', sans-serif; font-size: 14px; color: #262626;
        background: #fff; transition: border-color 0.2s;
    }
    .form-group input:focus, .form-group textarea:focus, .form-group select:focus {
        outline: none; border-color: #003c32;
    }
    .form-group textarea { resize: vertical; min-height: 60px; }
    .form-group .hint { font-size: 12px; color: #26262699; margin-top: 4px; }
    .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
    .new-section-row {
        display: none; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 8px;
    }
    .new-section-row.visible { display: grid; }
    .form-divider {
        border: none; border-top: 1px solid #e5e2de; margin: 20px 0;
    }
    .form-section-label {
        font-size: 11px; font-weight: 600; color: #26262699; text-transform: uppercase;
        letter-spacing: 0.5px; margin-bottom: 12px;
    }
    .form-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 24px; }
    .form-actions button {
        padding: 10px 24px; border-radius: 8px; font-size: 14px; font-weight: 600;
        cursor: pointer; font-family: 'DM Sans', sans-serif; transition: background 0.2s;
    }
    .btn-cancel { background: #fff; color: #003c32; border: 1.5px solid #e5e2de; }
    .btn-cancel:hover { background: #f8f6f3; }
    .btn-save { background: #003c32; color: #fff; border: 1.5px solid #003c32; }
    .btn-save:hover { background: #005a4a; }
    .empty-state { text-align: center; padding: 80px 32px; }
    .delete-btn {
        position: absolute; top: 12px; right: 12px; width: 28px; height: 28px;
        border-radius: 50%; border: 1px solid #e5e2de; background: #fff; color: #26262699;
        font-size: 14px; cursor: pointer; display: none; align-items: center; justify-content: center;
        transition: background 0.2s, color 0.2s, border-color 0.2s;
    }
    .card:hover .delete-btn { display: flex; }
    .delete-btn:hover { background: #ef4444; color: #fff; border-color: #ef4444; }
    .card { position: relative; }
"""

VITABLE_LOGO_SVG = """<svg width="98" height="24" viewBox="0 0 98 24" fill="none" xmlns="http://www.w3.org/2000/svg"><g fill="#003c32"><path d="M33.3685 19.9703V10.9364H31.2483V8.30041H33.3685V4.36109H36.6377V8.30041H39.73V10.9364H36.6377V19.378C36.6377 20.2664 37.1088 20.9477 38.3162 20.9477C38.6697 20.9477 39.1702 20.8886 39.73 20.6814V23.2582C39.1702 23.7323 38.169 23.8803 37.3444 23.8803C35.018 23.8803 33.3685 22.7251 33.3685 19.9703Z"/><path d="M40.909 16.0031C40.909 10.7007 44.708 8.00565 48.3304 8.00565C51.128 8.00565 53.0719 9.54601 53.6314 10.7604H53.7198V8.30179H56.9593V23.7038H53.7198V21.2452H53.6314C53.0719 22.4596 51.128 23.9999 48.3304 23.9999C44.708 23.9999 40.909 21.3048 40.909 16.0031ZM48.9487 21.038C51.4227 21.038 53.808 19.3203 53.808 16.0031C53.808 12.6853 51.4227 10.9676 48.9487 10.9676C46.5044 10.9676 44.1189 12.6853 44.1189 16.0031C44.1189 19.3203 46.5044 21.038 48.9487 21.038Z"/><path d="M62.8496 2.67432V10.7607H62.938C63.4975 9.54629 65.4411 8.00593 68.239 8.00593C71.8614 8.00593 75.6606 10.701 75.6606 16.0033C75.6606 21.3051 71.8614 24.0002 68.239 24.0002C65.4411 24.0002 63.4975 22.4599 62.938 21.2455H62.8496V23.7041H59.6101V2.67432H62.8496ZM67.6207 21.0383C70.065 21.0383 72.4503 19.3206 72.4503 16.0033C72.4503 12.6856 70.065 10.9679 67.6207 10.9679C65.1467 10.9679 62.7611 12.6856 62.7611 16.0033C62.7611 19.3206 65.1467 21.0383 67.6207 21.0383Z"/><path d="M77.5758 2.67432H80.8153V23.7041H77.5758V2.67432Z"/><path d="M82.7284 16.0031C82.7284 10.8195 86.5279 8.00565 90.4151 8.00565C94.3029 8.00565 98.5438 10.7897 97.8072 17.2468H85.7918C86.2923 19.9126 88.3831 21.275 91.0046 21.275C92.6537 21.275 94.126 20.7419 95.245 19.6755L96.7766 21.275C95.4515 22.9336 93.2426 23.9999 90.6508 23.9999C86.4983 23.9999 82.7284 21.127 82.7284 16.0031ZM94.9214 14.818C94.7445 12.1522 92.6241 10.7897 90.4448 10.7897C88.2947 10.7897 86.2335 12.093 85.7622 14.818H94.9214Z"/><path d="M30.2986 3.74991C30.2986 5.04433 29.2551 6.09366 27.9679 6.09366C26.6806 6.09366 25.6371 5.04433 25.6371 3.74991C25.6371 2.45549 26.6806 1.40616 27.9679 1.40616C29.2551 1.40616 30.2986 2.45549 30.2986 3.74991Z"/><path d="M29.3646 8.16812V23.7036H26.0957V11.9922C24.6896 12.9988 23.0441 13.6048 21.1553 13.785C20.6344 13.8346 20.1072 13.8456 19.5801 13.818C18.3087 17.1757 16.318 20.6711 14.3272 23.698H8.73682C8.66825 23.698 8.60916 23.6555 8.59503 23.5958C6.96315 16.7037 4.1863 9.23539 0.0230398 3.46515C-0.0264163 3.39661 0.00699233 3.30519 0.0922495 3.27542L3.45891 2.09978C3.52381 2.07711 3.59781 2.09895 3.63468 2.15157C7.93657 8.29044 10.3125 14.7877 12.0325 21.6666C14.2403 18.304 14.8827 15.7219 15.9334 13.0517C14.2899 12.4177 12.8014 11.4197 11.6417 10.1296C9.07417 7.26819 8.4912 4.26893 10.0789 2.10219C11.313 0.415102 13.6449 -0.362298 15.8714 0.161476C18.7738 0.839641 20.6592 3.3868 20.901 6.97048C20.9445 7.63757 20.9197 8.33778 20.8328 9.06555C20.3198 9.17617 19.7694 9.21006 19.2331 9.16721C18.0908 9.07597 17.2612 8.19879 17.1871 7.18137L17.1861 7.16895C17.0187 4.70999 15.9086 3.5908 14.9225 3.35921C14.2527 3.21036 13.5572 3.41595 13.1984 3.90506C12.6774 4.61075 12.7642 6.07732 14.5504 8.06211C15.214 8.8064 16.0388 9.40185 16.9443 9.82087C18.1598 10.4825 19.5987 10.6148 20.7336 10.4935C23.0655 10.273 24.7112 9.23737 25.9888 6.95483L29.3646 8.16812Z"/></g></svg>"""


# ---------------------------------------------------------------------------
# HTML rendering
# ---------------------------------------------------------------------------

def escape_html(s):
    """Escape HTML special characters."""
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def render_card(a):
    """Render a single automation card on the homepage."""
    status_colors = {"active": "#22c55e", "planning": "#a855f7", "complete": "#3b82f6", "manual": "#3b82f6"}
    status_color = status_colors.get(a["status"], "#ef4444")
    stat1_label = a.get("stat1_label", "Builds")
    has_run_script = a.get("run_script") and os.path.exists(a["run_script"])
    run_btn = f"""<button class="card-run-btn" onclick="runAutomation(event, '{a['id']}')" title="Run now">&#9654;</button>""" if has_run_script else ""
    last_run_display = a["last_run"][-8:] if len(a["last_run"]) > 8 else a["last_run"]
    return f"""
        <a href="/automation/{a['id']}" class="card">
            <button class="delete-btn" onclick="deleteProject(event, '{a['id']}')" title="Remove project">&times;</button>
            <div class="card-header">
                <h2>{escape_html(a['name'])}</h2>
                <div class="card-header-right">
                    {run_btn}
                    <span class="status" style="background:{status_color}">
                        {a['status'].upper()}
                    </span>
                </div>
            </div>
            <p class="card-desc">{escape_html(a['description'])}</p>
            <div class="card-stats">
                <div class="stat">
                    <span class="stat-value">{a['enrollments_count']}</span>
                    <span class="stat-label">{escape_html(stat1_label)}</span>
                </div>
                <div class="stat">
                    <span class="stat-value">{a['errors_count']}</span>
                    <span class="stat-label">Errors</span>
                </div>
                <div class="stat">
                    <span class="stat-value">{escape_html(last_run_display)}</span>
                    <span class="stat-label">Last Run</span>
                </div>
            </div>
        </a>
        """


def render_main_page(automations, config):
    """Render the homepage with all automation cards grouped by section."""
    sections_config = config.get("sections", {})
    section_order = config.get("section_order", list(sections_config.keys()))
    dashboard_config = config.get("dashboard", {})
    title = dashboard_config.get("title", "Claude Projects")
    favicon = dashboard_config.get("favicon", "")

    # Group automations by section
    sections = {}
    for a in automations:
        section = a.get("section", "other")
        sections.setdefault(section, []).append(a)

    body = ""
    for key in section_order:
        items = sections.get(key, [])
        if not items:
            continue
        label = sections_config.get(key, key)
        cards = "".join(render_card(a) for a in items)
        body += f"""
        <details class="dashboard-section" open>
            <summary class="section-heading">{escape_html(label)}</summary>
            <div class="cards">{cards}</div>
        </details>
        """

    # Build section options for the Add Project form
    section_options = ""
    for key in section_order:
        label = sections_config.get(key, key)
        section_options += f'<option value="{escape_html(key)}">{escape_html(label)}</option>\n'

    favicon_tag = f'<link rel="icon" href="{favicon}">' if favicon else ""

    return f"""<!DOCTYPE html>
<html>
<head>
    <title>{escape_html(title)}</title>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    {favicon_tag}
    <style>{CSS}</style>
</head>
<body>
    <header>
        <div class="header-top">
            <div class="logo-mark">
                {VITABLE_LOGO_SVG}
            </div>
        </div>
        <h1>{escape_html(title)}</h1>
        <button class="add-project-btn" onclick="openAddModal()">+ Add Project</button>
    </header>
    <main>
        {body}
        {f'<div class="empty-state"><p class="empty">No projects yet.</p><p style="color:#26262699;margin-top:8px">Click <strong>+ Add Project</strong> above to get started.</p></div>' if not automations else ''}
    </main>
    <div class="run-modal-overlay" id="runModal">
        <div class="run-modal">
            <div class="run-modal-header">
                <h3 id="runModalTitle">Running...</h3>
                <span class="run-modal-status running" id="runModalStatus">RUNNING</span>
            </div>
            <div class="run-modal-body">
                <div class="run-modal-output" id="runModalOutput">Starting automation...</div>
            </div>
            <div class="run-modal-footer">
                <button class="run-modal-reload" id="runModalReload" onclick="location.reload()">Reload Dashboard</button>
                <button class="run-modal-close" onclick="closeRunModal()">Close</button>
            </div>
        </div>
    </div>
    <script>
    setTimeout(() => location.reload(), 60000);
    let autoReloadTimer = null;
    function openRunModal(name) {{
        const modal = document.getElementById('runModal');
        document.getElementById('runModalTitle').textContent = name;
        const status = document.getElementById('runModalStatus');
        status.textContent = 'RUNNING';
        status.className = 'run-modal-status running';
        document.getElementById('runModalOutput').textContent = 'Starting automation...';
        document.getElementById('runModalReload').style.display = 'none';
        modal.classList.add('visible');
        if (autoReloadTimer) clearTimeout(autoReloadTimer);
    }}
    function closeRunModal() {{
        document.getElementById('runModal').classList.remove('visible');
        if (autoReloadTimer) {{ clearTimeout(autoReloadTimer); autoReloadTimer = null; }}
    }}
    document.getElementById('runModal').addEventListener('click', function(e) {{
        if (e.target === this) closeRunModal();
    }});
    function runAutomation(e, id) {{
        e.preventDefault();
        e.stopPropagation();
        const btn = e.currentTarget;
        if (btn.classList.contains('running')) return;
        const name = btn.closest('.card').querySelector('h2').textContent;
        btn.classList.remove('done', 'error');
        btn.classList.add('running');
        btn.innerHTML = '&#9679;';
        openRunModal(name);
        fetch('/api/run/' + id, {{ method: 'POST' }})
            .then(r => r.json())
            .then(data => {{
                btn.classList.remove('running');
                const status = document.getElementById('runModalStatus');
                const output = document.getElementById('runModalOutput');
                const reload = document.getElementById('runModalReload');
                if (data.success) {{
                    btn.classList.add('done');
                    btn.innerHTML = '&#10003;';
                    status.textContent = 'SUCCESS';
                    status.className = 'run-modal-status success';
                    output.textContent = data.output || 'Completed successfully.';
                    reload.style.display = 'inline-block';
                    autoReloadTimer = setTimeout(() => location.reload(), 8000);
                }} else {{
                    btn.classList.add('error');
                    btn.innerHTML = '&#10007;';
                    status.textContent = 'FAILED';
                    status.className = 'run-modal-status error';
                    output.textContent = data.error || 'Unknown error.';
                    setTimeout(() => {{ btn.classList.remove('error'); btn.innerHTML = '&#9654;'; }}, 5000);
                }}
            }})
            .catch(err => {{
                btn.classList.remove('running');
                btn.classList.add('error');
                btn.innerHTML = '&#10007;';
                const status = document.getElementById('runModalStatus');
                status.textContent = 'FAILED';
                status.className = 'run-modal-status error';
                document.getElementById('runModalOutput').textContent = 'Network error - could not reach server.';
                setTimeout(() => {{ btn.classList.remove('error'); btn.innerHTML = '&#9654;'; }}, 5000);
            }});
    }}
    </script>

    <!-- Add Project Modal -->
    <div class="add-modal-overlay" id="addModal">
        <div class="add-modal">
            <div class="add-modal-header">
                <h3>Add Project</h3>
                <button class="add-modal-close" onclick="closeAddModal()">&times;</button>
            </div>
            <div class="add-modal-body">
                <form id="addProjectForm" onsubmit="return saveProject(event)">
                    <div class="form-group">
                        <label>Project Name *</label>
                        <input type="text" id="ap-name" required placeholder="e.g., Weekly Pipeline Report">
                    </div>
                    <div class="form-group">
                        <label>Description *</label>
                        <textarea id="ap-desc" required placeholder="What does this project do?"></textarea>
                    </div>
                    <div class="form-group">
                        <label>Section *</label>
                        <select id="ap-section" onchange="toggleNewSection()">
                            {section_options}
                            <option value="__new__">+ Create New Section</option>
                        </select>
                    </div>
                    <div class="new-section-row" id="newSectionRow">
                        <div class="form-group">
                            <label>Section ID</label>
                            <input type="text" id="ap-new-section-id" placeholder="e.g., weekly-reports">
                            <div class="hint">Lowercase with hyphens, no spaces</div>
                        </div>
                        <div class="form-group">
                            <label>Section Label</label>
                            <input type="text" id="ap-new-section-label" placeholder="e.g., Weekly Reports">
                        </div>
                    </div>

                    <hr class="form-divider">
                    <div class="form-section-label">Optional Settings</div>

                    <div class="form-row">
                        <div class="form-group">
                            <label>Schedule</label>
                            <input type="text" id="ap-schedule" placeholder="e.g., Mondays at 4:00 PM">
                        </div>
                        <div class="form-group">
                            <label>Stat Label</label>
                            <input type="text" id="ap-stat-label" placeholder="e.g., Docs Built" value="Builds">
                        </div>
                    </div>
                    <div class="form-group">
                        <label>Run Script</label>
                        <input type="text" id="ap-run-script" placeholder="e.g., ~/.claude/my-project/run-build.sh">
                        <div class="hint">Path to the shell or Python script that runs this project</div>
                    </div>
                    <div class="form-row">
                        <div class="form-group">
                            <label>Log Directory</label>
                            <input type="text" id="ap-log-dir" placeholder="e.g., ~/.claude/my-project/logs/">
                        </div>
                        <div class="form-group">
                            <label>Log Prefix</label>
                            <input type="text" id="ap-log-prefix" placeholder="build-" value="build-">
                        </div>
                    </div>
                    <div class="form-row">
                        <div class="form-group">
                            <label>Launchd ID</label>
                            <input type="text" id="ap-launchd" placeholder="e.g., com.vitable.my-project">
                        </div>
                        <div class="form-group">
                            <label>Status Override</label>
                            <select id="ap-status">
                                <option value="">Auto-detect</option>
                                <option value="active">Active</option>
                                <option value="planning">Planning</option>
                                <option value="complete">Complete</option>
                                <option value="manual">Manual</option>
                            </select>
                        </div>
                    </div>
                    <div class="form-group">
                        <label>Data Sources</label>
                        <input type="text" id="ap-sources" placeholder="e.g., HubSpot, Slack, Notion (comma-separated)">
                    </div>

                    <div class="form-actions">
                        <button type="button" class="btn-cancel" onclick="closeAddModal()">Cancel</button>
                        <button type="submit" class="btn-save" id="saveBtn">Add Project</button>
                    </div>
                </form>
            </div>
        </div>
    </div>

    <script>
    function openAddModal() {{
        document.getElementById('addModal').classList.add('visible');
        document.getElementById('ap-name').focus();
    }}
    function closeAddModal() {{
        document.getElementById('addModal').classList.remove('visible');
        document.getElementById('addProjectForm').reset();
        document.getElementById('newSectionRow').classList.remove('visible');
    }}
    document.getElementById('addModal').addEventListener('click', function(e) {{
        if (e.target === this) closeAddModal();
    }});
    function toggleNewSection() {{
        const sel = document.getElementById('ap-section');
        const row = document.getElementById('newSectionRow');
        if (sel.value === '__new__') {{
            row.classList.add('visible');
            document.getElementById('ap-new-section-id').focus();
        }} else {{
            row.classList.remove('visible');
        }}
    }}
    function saveProject(e) {{
        e.preventDefault();
        const btn = document.getElementById('saveBtn');
        btn.disabled = true;
        btn.textContent = 'Saving...';

        const name = document.getElementById('ap-name').value.trim();
        const sectionSel = document.getElementById('ap-section').value;
        const sources = document.getElementById('ap-sources').value.trim();

        const data = {{
            name: name,
            description: document.getElementById('ap-desc').value.trim(),
            section: sectionSel === '__new__' ? document.getElementById('ap-new-section-id').value.trim() : sectionSel,
            schedule: document.getElementById('ap-schedule').value.trim(),
            stat1_label: document.getElementById('ap-stat-label').value.trim() || 'Builds',
            run_script: document.getElementById('ap-run-script').value.trim(),
            log_dir: document.getElementById('ap-log-dir').value.trim(),
            log_prefix: document.getElementById('ap-log-prefix').value.trim() || 'build-',
            launchd_id: document.getElementById('ap-launchd').value.trim(),
            status: document.getElementById('ap-status').value,
            data_sources: sources ? sources.split(',').map(s => s.trim()).filter(Boolean) : [],
        }};

        if (sectionSel === '__new__') {{
            data.new_section_label = document.getElementById('ap-new-section-label').value.trim();
        }}

        fetch('/api/projects', {{ method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(data) }})
            .then(r => r.json())
            .then(result => {{
                if (result.success) {{
                    location.reload();
                }} else {{
                    alert('Error: ' + (result.error || 'Unknown'));
                    btn.disabled = false;
                    btn.textContent = 'Add Project';
                }}
            }})
            .catch(err => {{
                alert('Error: ' + err.message);
                btn.disabled = false;
                btn.textContent = 'Add Project';
            }});
        return false;
    }}
    function deleteProject(e, id) {{
        e.preventDefault();
        e.stopPropagation();
        const name = e.currentTarget.closest('.card').querySelector('h2').textContent;
        if (!confirm('Remove "' + name + '" from your dashboard?')) return;
        fetch('/api/projects/' + id, {{ method: 'DELETE' }})
            .then(r => r.json())
            .then(result => {{
                if (result.success) location.reload();
                else alert('Error: ' + (result.error || 'Unknown'));
            }});
    }}
    </script>
</body>
</html>"""


def render_generic_detail(stats, config):
    """Render a generic detail page for any automation (fallback when no custom view exists)."""
    title = config.get("dashboard", {}).get("title", "Claude Projects")
    status_colors = {"active": "#22c55e", "planning": "#a855f7", "complete": "#3b82f6", "manual": "#3b82f6"}
    status_color = status_colors.get(stats["status"], "#ef4444")

    sources_html = "".join(f'<span class="tag">{escape_html(s)}</span>' for s in stats.get("data_sources", []))
    sources_section = f"""
    <section>
        <h2>Data Sources</h2>
        <div class="tags">{sources_html}</div>
    </section>""" if stats.get("data_sources") else ""

    links_html = ""
    for label, url in stats.get("links", {}).items():
        links_html += f'<div class="step"><a href="{escape_html(url)}" target="_blank" style="color:#266150">{escape_html(label)}</a></div>'
    links_section = f"""
    <section>
        <h2>Links</h2>
        <div class="how-it-works">{links_html}</div>
    </section>""" if links_html else ""

    errors_html = ""
    if stats.get("recent_errors"):
        rows = "".join(f"<tr><td style='color:#f87171'>{escape_html(e)}</td></tr>" for e in stats["recent_errors"][:10])
        errors_html = f"""
    <section>
        <h2>Recent Errors</h2>
        <div class="table-wrap"><table><tbody>{rows}</tbody></table></div>
    </section>"""

    log_rows = ""
    for line in stats.get("all_logs", [])[:50]:
        level = "log-info"
        if "[ERROR]" in line:
            level = "log-error"
        elif "[WARN]" in line:
            level = "log-warn"
        log_rows += f"<div class='log-line {level}'>{escape_html(line.strip())}</div>"
    logs_section = f"""
    <section>
        <h2>Recent Logs</h2>
        <div class="log-box">{log_rows if log_rows else '<div class="log-line log-info">No recent logs found.</div>'}</div>
    </section>""" if stats.get("all_logs") or not stats.get("detail_view") else ""

    files_section = ""
    file_items = []
    if stats.get("run_script"):
        file_items.append(f'<div class="step">Run Script: <code>{escape_html(stats["run_script"])}</code></div>')
    if stats.get("log_dir"):
        file_items.append(f'<div class="step">Logs: <code>{escape_html(expand_path(stats["log_dir"]))}</code></div>')
    if stats.get("launchd_id"):
        file_items.append(f'<div class="step">Launchd: <code>{escape_html(stats["launchd_id"])}</code></div>')
    if file_items:
        files_section = f"""
    <section>
        <h2>Files</h2>
        <div class="how-it-works">{"".join(file_items)}</div>
    </section>"""

    schedule_display = stats.get("schedule", "")
    schedule_stat = f'<div class="stat-card"><div class="stat-value">{escape_html(schedule_display[:20])}</div><div class="stat-label">Schedule</div></div>' if schedule_display else ""

    has_run_script = stats.get("run_script") and os.path.exists(stats["run_script"])
    run_btn_html = f"""
    <div style="margin:20px 32px">
        <button class="card-run-btn" style="width:auto;height:auto;border-radius:8px;padding:10px 20px;font-size:14px;font-weight:600;gap:6px"
                onclick="runNow()" id="detailRunBtn">&#9654; Run Now</button>
        <span id="detailRunStatus" style="color:#26262699;margin-left:12px;font-size:14px"></span>
    </div>
    <script>
    function runNow() {{
        const btn = document.getElementById('detailRunBtn');
        const status = document.getElementById('detailRunStatus');
        btn.disabled = true;
        btn.style.background = '#FF5A24';
        btn.style.color = '#fff';
        btn.style.borderColor = '#FF5A24';
        btn.innerHTML = '&#9679; Running...';
        status.textContent = 'Executing...';
        fetch('/api/run/{stats["id"]}', {{ method: 'POST' }})
            .then(r => r.json())
            .then(data => {{
                if (data.success) {{
                    btn.style.background = '#22c55e';
                    btn.style.borderColor = '#22c55e';
                    btn.innerHTML = '&#10003; Done';
                    status.textContent = 'Completed. Refreshing...';
                    setTimeout(() => location.reload(), 2000);
                }} else {{
                    btn.style.background = '#ef4444';
                    btn.style.borderColor = '#ef4444';
                    btn.innerHTML = '&#10007; Failed';
                    status.textContent = data.error || 'Unknown error';
                    setTimeout(() => {{
                        btn.disabled = false;
                        btn.style.background = '#fff';
                        btn.style.color = '#003c32';
                        btn.style.borderColor = '#003c32';
                        btn.innerHTML = '&#9654; Run Now';
                    }}, 5000);
                }}
            }})
            .catch(e => {{
                btn.innerHTML = '&#10007; Error';
                status.textContent = e.message;
            }});
    }}
    </script>""" if has_run_script else ""

    return f"""<!DOCTYPE html>
<html><head>
    <title>{escape_html(stats['name'])} - {escape_html(title)}</title>
    <meta charset="utf-8">
    <style>{CSS}</style>
</head><body>
    <a href="/" class="back">&larr; All Projects</a>
    <div class="header">
        <h1>{escape_html(stats['name'])}</h1>
        <span class="status" style="background:{status_color}">{stats['status'].upper()}</span>
    </div>
    <p style="color:#26262699;margin-top:-8px;padding:0 32px">{escape_html(stats['description'])}</p>

    <div class="stats-grid">
        <div class="stat-card"><div class="stat-value">{stats['builds_completed']}</div><div class="stat-label">{escape_html(stats.get('stat1_label', 'Builds'))}</div></div>
        <div class="stat-card"><div class="stat-value">{stats['errors_count']}</div><div class="stat-label">Errors</div></div>
        <div class="stat-card"><div class="stat-value">{escape_html(stats['last_run'][-10:] if len(stats['last_run']) > 10 else stats['last_run'])}</div><div class="stat-label">Last Run</div></div>
        {schedule_stat}
    </div>

    {run_btn_html}
    {sources_section}
    {links_section}
    {errors_html}
    {logs_section}
    {files_section}
</body></html>"""


def render_custom_detail(stats, template_name, config):
    """Load a custom detail view HTML template and substitute variables."""
    template_path = os.path.join(DETAIL_VIEWS_DIR, template_name)
    if not os.path.exists(template_path):
        return render_generic_detail(stats, config)

    try:
        with open(template_path) as f:
            template = f.read()
    except Exception:
        return render_generic_detail(stats, config)

    title = config.get("dashboard", {}).get("title", "Claude Projects")
    status_colors = {"active": "#22c55e", "planning": "#a855f7", "complete": "#3b82f6", "manual": "#3b82f6"}
    status_color = status_colors.get(stats["status"], "#ef4444")

    # Build substitution context
    sources_html = "".join(f'<span class="tag">{escape_html(s)}</span>' for s in stats.get("data_sources", []))
    links_html = ""
    for label, url in stats.get("links", {}).items():
        links_html += f'<div class="step"><a href="{escape_html(url)}" target="_blank" style="color:#266150">{escape_html(label)}</a></div>'
    errors_rows = "".join(f"<tr><td style='color:#f87171'>{escape_html(e)}</td></tr>" for e in stats.get("recent_errors", [])[:10])
    log_rows = ""
    for line in stats.get("all_logs", [])[:50]:
        level = "log-info"
        if "[ERROR]" in line:
            level = "log-error"
        elif "[WARN]" in line:
            level = "log-warn"
        log_rows += f"<div class='log-line {level}'>{escape_html(line.strip())}</div>"

    replacements = {
        "{{CSS}}": CSS,
        "{{TITLE}}": escape_html(title),
        "{{NAME}}": escape_html(stats["name"]),
        "{{DESCRIPTION}}": escape_html(stats["description"]),
        "{{STATUS}}": stats["status"].upper(),
        "{{STATUS_COLOR}}": status_color,
        "{{BUILDS_COMPLETED}}": str(stats["builds_completed"]),
        "{{STAT1_LABEL}}": escape_html(stats.get("stat1_label", "Builds")),
        "{{ERRORS_COUNT}}": str(stats["errors_count"]),
        "{{LAST_RUN}}": escape_html(stats["last_run"]),
        "{{SCHEDULE}}": escape_html(stats.get("schedule", "")),
        "{{SOURCES_HTML}}": sources_html,
        "{{LINKS_HTML}}": links_html,
        "{{ERRORS_ROWS}}": errors_rows,
        "{{LOG_ROWS}}": log_rows,
        "{{RUN_SCRIPT}}": escape_html(stats.get("run_script", "")),
        "{{LOG_DIR}}": escape_html(expand_path(stats.get("log_dir", ""))),
        "{{LAUNCHD_ID}}": escape_html(stats.get("launchd_id", "")),
        "{{ID}}": escape_html(stats["id"]),
    }

    result = template
    for key, value in replacements.items():
        result = result.replace(key, value)
    return result


# ---------------------------------------------------------------------------
# HTTP Server
# ---------------------------------------------------------------------------

class DashboardHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        config = load_config()

        if path == "/" or path == "":
            automations = gather_all_stats(config)
            html = render_main_page(automations, config)
            self.respond(200, html)

        elif path.startswith("/automation/"):
            auto_id = path.replace("/automation/", "")
            # Find the automation in config
            auto_config = None
            for a in config.get("automations", []):
                if a["id"] == auto_id:
                    auto_config = a
                    break
            if not auto_config:
                self.respond(404, "<h1>Automation not found</h1>")
                return

            stats = gather_automation_stats(auto_config)
            detail_view = auto_config.get("detail_view", "")
            if detail_view:
                html = render_custom_detail(stats, detail_view, config)
            else:
                html = render_generic_detail(stats, config)
            self.respond(200, html)

        elif path == "/api/config":
            self.respond_json(config)

        else:
            self.respond(404, "<h1>Not Found</h1>")

    def read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length:
            return self.rfile.read(length)
        return b""

    def do_DELETE(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/api/projects/"):
            auto_id = path.replace("/api/projects/", "")
            try:
                config = load_config()
                config["automations"] = [a for a in config.get("automations", []) if a["id"] != auto_id]
                save_config(config)
                self.respond_json({"success": True})
            except Exception as e:
                self.respond_json({"success": False, "error": str(e)})
        else:
            self.respond(404, "<h1>Not Found</h1>")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        config = load_config()

        if path == "/api/projects":
            try:
                body = json.loads(self.read_body())
                name = body.get("name", "").strip()
                if not name:
                    self.respond_json({"success": False, "error": "Name is required"})
                    return

                # Generate ID from name
                auto_id = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')

                # Check for duplicate
                for a in config.get("automations", []):
                    if a["id"] == auto_id:
                        self.respond_json({"success": False, "error": f"A project with ID '{auto_id}' already exists"})
                        return

                # Handle new section creation
                section = body.get("section", "other")
                new_section_label = body.get("new_section_label", "")
                if new_section_label and section not in config.get("sections", {}):
                    config.setdefault("sections", {})[section] = new_section_label
                    config.setdefault("section_order", []).append(section)

                # Build automation entry
                entry = {"id": auto_id, "name": name}
                entry["description"] = body.get("description", "")
                entry["section"] = section
                for field in ["schedule", "stat1_label", "run_script", "log_dir", "log_prefix", "launchd_id"]:
                    val = body.get(field, "").strip() if isinstance(body.get(field), str) else body.get(field, "")
                    if val:
                        entry[field] = val
                if body.get("status"):
                    entry["status"] = body["status"]
                if body.get("data_sources"):
                    entry["data_sources"] = body["data_sources"]

                config.setdefault("automations", []).append(entry)
                save_config(config)
                self.respond_json({"success": True, "id": auto_id})
            except json.JSONDecodeError:
                self.respond_json({"success": False, "error": "Invalid JSON"})
            except Exception as e:
                self.respond_json({"success": False, "error": str(e)})
            return

        elif path.startswith("/api/run/"):
            auto_id = path.replace("/api/run/", "")
            # Find run script
            script_path = None
            for a in config.get("automations", []):
                if a["id"] == auto_id:
                    script_path = expand_path(a.get("run_script", ""))
                    break

            if not script_path or not os.path.exists(script_path):
                self.respond_json({"success": False, "error": f"No run script found for '{auto_id}'"})
                return

            try:
                if script_path.endswith(".py"):
                    cmd = ["python3", script_path]
                else:
                    cmd = ["bash", script_path]
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=600,
                    env={**os.environ, "HOME": os.path.expanduser("~")}
                )
                if result.returncode == 0:
                    self.respond_json({"success": True, "output": result.stdout[-500:]})
                else:
                    self.respond_json({"success": False, "error": (result.stderr or result.stdout)[-500:]})
            except subprocess.TimeoutExpired:
                self.respond_json({"success": False, "error": "Run timed out after 10 minutes"})
            except Exception as e:
                self.respond_json({"success": False, "error": str(e)})
        else:
            self.respond(404, "<h1>Not Found</h1>")

    def respond(self, code, html):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())

    def respond_json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(data, default=str).encode())

    def log_message(self, format, *args):
        pass  # Suppress server logs


def main():
    config = load_config()
    port = config.get("dashboard", {}).get("port", 5111)
    title = config.get("dashboard", {}).get("title", "Claude Projects")
    server = http.server.HTTPServer(("localhost", port), DashboardHandler)
    print(f"{title} running at http://localhost:{port}")
    print("Press Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down")
        server.shutdown()


if __name__ == "__main__":
    main()
