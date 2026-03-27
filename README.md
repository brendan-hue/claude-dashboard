# Claude Automations Dashboard

A config-driven local web dashboard for managing and monitoring Claude-built automations. Built with Vitable branding.

## Quick Start

```bash
# 1. Clone this repo
git clone https://github.com/vitable-health/claude-dashboard.git

# 2. Edit the config to register your automations
cd claude-dashboard
open automations.json

# 3. Start the dashboard
python3 server.py

# 4. Open in browser
open http://localhost:5111
```

No dependencies required - pure Python 3 standard library.

## Configuration

All automations are defined in `automations.json`. Here's what each field does:

### Dashboard Settings

```json
{
  "dashboard": {
    "title": "My Claude Projects",
    "favicon": "https://example.com/favicon.png",
    "port": 5111
  }
}
```

### Sections

Define section names and display order:

```json
{
  "sections": {
    "weekly-meetings": "Weekly Recurring Meetings",
    "1on1": "1:1s",
    "reports": "Reports"
  },
  "section_order": ["weekly-meetings", "1on1", "reports"]
}
```

### Automations

Each automation entry supports these fields:

| Field | Required | Description |
|-------|----------|-------------|
| `id` | Yes | Unique identifier (used in URLs) |
| `name` | Yes | Display name on the card |
| `description` | Yes | What this automation does |
| `section` | Yes | Which section to group it in |
| `schedule` | No | Human-readable schedule (e.g., "Mondays at 4 PM") |
| `stat1_label` | No | Label for the primary stat (default: "Builds") |
| `run_script` | No | Path to shell/python script to run it |
| `log_dir` | No | Path to log directory |
| `log_prefix` | No | Log filename prefix (default: "build-") |
| `log_type` | No | "build" or "scan" (default: "build") |
| `launchd_id` | No | macOS launchd job ID for auto-detecting active/inactive |
| `cron_pattern` | No | Cron pattern string for auto-detecting active/inactive |
| `status` | No | Override status manually: "active", "planning", "complete", "manual" |
| `last_run` | No | Override last run date manually |
| `detail_view` | No | Custom HTML template filename in `detail-views/` |
| `data_sources` | No | Array of data source names (shown as tags) |
| `links` | No | Object of label/URL pairs |

### Status Detection

Status is automatically detected in this order:
1. If `status` is set in config, that value is used
2. If `launchd_id` is set and the job is loaded, status = "active"
3. If `cron_pattern` is set and found in crontab, status = "active"
4. If `run_script` exists on disk, status = "inactive"
5. Otherwise, status = "manual"

### Log Reading

The dashboard reads logs in two modes:

- **Build mode** (`log_type: "build"`): Reads files matching `{log_prefix}*.log` in `log_dir`. Counts files with "completed" or "success" as successful builds.
- **Scan mode** (`log_type: "scan"`): Reads daily log files (`YYYY-MM-DD.log`) and looks for completion markers.

## Custom Detail Views

For automations that need more than the generic detail page, create an HTML template in `detail-views/`.

### Available Template Variables

| Variable | Description |
|----------|-------------|
| `{{CSS}}` | Full Vitable-branded stylesheet |
| `{{TITLE}}` | Dashboard title from config |
| `{{NAME}}` | Automation name |
| `{{DESCRIPTION}}` | Automation description |
| `{{STATUS}}` | Status text (uppercase) |
| `{{STATUS_COLOR}}` | Hex color for status badge |
| `{{BUILDS_COMPLETED}}` | Number of successful builds |
| `{{STAT1_LABEL}}` | Primary stat label |
| `{{ERRORS_COUNT}}` | Number of recent errors |
| `{{LAST_RUN}}` | Last run timestamp |
| `{{SCHEDULE}}` | Schedule description |
| `{{SOURCES_HTML}}` | Pre-rendered data source tags |
| `{{LINKS_HTML}}` | Pre-rendered link items |
| `{{ERRORS_ROWS}}` | Pre-rendered error table rows |
| `{{LOG_ROWS}}` | Pre-rendered log lines |
| `{{RUN_SCRIPT}}` | Path to run script |
| `{{LOG_DIR}}` | Path to log directory |
| `{{LAUNCHD_ID}}` | Launchd job identifier |
| `{{ID}}` | Automation ID |

### Example Template

See `detail-views/example-weekly-agenda.html` for a complete example.

## Features

- Vitable-branded UI (cream background, teal accents, DM Sans/DM Serif Display fonts)
- Auto-refreshes every 60 seconds
- Run automations directly from the dashboard with the play button
- Modal shows real-time run output
- Collapsible section groups
- Generic detail pages for any automation (no template needed)
- Custom HTML templates for rich detail views
- Auto-detects launchd/cron status
- Reads logs automatically from configured directories

## File Structure

```
claude-dashboard/
  server.py              # Main server (no dependencies)
  automations.json       # Your automation config
  detail-views/          # Custom HTML templates
    example-weekly-agenda.html
    example-report.html
  .claude-plugin/
    plugin.json          # Claude Code plugin manifest
  skills/
    dashboard/
      SKILL.md           # /dashboard skill
  README.md
```
