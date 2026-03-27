---
description: Launch or manage the Claude Automations Dashboard - a local web UI for tracking all your Claude-built automations
---

# Dashboard

This skill manages the Claude Automations Dashboard.

## Setup

1. Copy the dashboard files to `~/.claude/dashboard/`:
   ```bash
   cp -r /path/to/claude-dashboard/* ~/.claude/dashboard/
   ```

2. Edit `~/.claude/dashboard/automations.json` to register your automations. Each automation needs:
   - `id`: Unique identifier (used in URLs)
   - `name`: Display name
   - `description`: What it does
   - `section`: Which section to group it in (e.g., "1on1", "weekly-meetings", "reports")
   - `run_script`: Path to the shell/python script that runs it (optional)
   - `log_dir`: Path to the log directory (optional)
   - `log_prefix`: Log filename prefix, e.g., "build-" or "scan-" (default: "build-")
   - `launchd_id`: macOS launchd job ID for status detection (optional)
   - `detail_view`: Custom HTML template filename in `detail-views/` (optional)

3. Start the dashboard:
   ```bash
   python3 ~/.claude/dashboard/server.py
   ```

4. Open http://localhost:5111

## Custom Detail Views

Create HTML files in `detail-views/` using these template variables:
- `{{NAME}}`, `{{DESCRIPTION}}`, `{{STATUS}}`, `{{STATUS_COLOR}}`
- `{{BUILDS_COMPLETED}}`, `{{ERRORS_COUNT}}`, `{{LAST_RUN}}`, `{{SCHEDULE}}`
- `{{SOURCES_HTML}}`, `{{LINKS_HTML}}`, `{{ERRORS_ROWS}}`, `{{LOG_ROWS}}`
- `{{CSS}}` (includes full Vitable-branded stylesheet)
- `{{RUN_SCRIPT}}`, `{{LOG_DIR}}`, `{{LAUNCHD_ID}}`, `{{ID}}`

## Commands

- **Start**: `python3 ~/.claude/dashboard/server.py`
- **Add automation**: Edit `automations.json` and add an entry to the `automations` array
- **Add custom view**: Create an HTML file in `detail-views/` and reference it in the automation's `detail_view` field
