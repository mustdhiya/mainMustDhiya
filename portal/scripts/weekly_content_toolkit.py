# Weekly Content Toolkit
"""Generate weekly Ikigai analysis content using the Gemini AI gateway.

This script is intended to be run once per week (e.g., via the /schedule
slash command or a cron job). It will:
1. Load the prompt template for Ikigai analysis.
2. Call `generate_gemini_json` from `portal.services.ai_gateway`.
3. Save the raw JSON response and a rendered Markdown summary to
   `content/weekly/<YYYY>_week<WW>.md`.
4. Log the operation.

Configuration:
- `WEEKLY_PROMPT` – the prompt sent to Gemini. Adjust to match your
  content strategy.
- `OUTPUT_ROOT` – directory where weekly markdown files are stored.

Usage example (from the project root)::

    python -m portal.scripts.weekly_content_toolkit

You can also import the `run_weekly_content` function into a larger
automation workflow.
"""
import os
import datetime
import logging
from portal.services import ai_gateway

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ----- Configuration -----
WEEKLY_PROMPT = (
    "Create a concise Ikigai analysis for a weekly content piece. "
    "Include sections: Purpose, Passion, Profession, Mission, and a short "
    "actionable headline. Keep the total length under 300 words."
)
OUTPUT_ROOT = os.path.join(os.path.dirname(__file__), "..", "content", "weekly")

def ensure_output_dir():
    os.makedirs(OUTPUT_ROOT, exist_ok=True)

def get_week_identifier(date: datetime.date) -> str:
    """Return a string like '2026_week23' for the given date."""
    year, week, _ = date.isocalendar()
    return f"{year}_week{week:02d}"

def render_markdown(data: dict, week_id: str) -> str:
    """Create a simple markdown report from the Gemini JSON response."""
    # The exact keys depend on the Gemini model output. We'll attempt a generic
    # rendering assuming the JSON contains top‑level keys matching the sections.
    sections = ["Purpose", "Passion", "Profession", "Mission"]
    md_lines = [f"# Weekly Ikigai Insight – {week_id}", ""]
    for sec in sections:
        value = data.get(sec.lower()) or data.get(sec) or "(not provided)"
        md_lines.append(f"## {sec}\n{value}\n")
    # Add a headline if present
    headline = data.get("headline") or data.get("title")
    if headline:
        md_lines.insert(1, f"**Headline:** {headline}\n")
    return "\n".join(md_lines)

def run_weekly_content(date: datetime.date | None = None):
    if date is None:
        date = datetime.date.today()
    week_id = get_week_identifier(date)
    logger.info("Generating weekly Ikigai content for %s", week_id)

    # Call Gemini gateway – it will handle multi‑key failover automatically.
    result = ai_gateway.generate_gemini_json(WEEKLY_PROMPT)
    if not result:
        logger.error("Gemini call failed – no result returned")
        return

    # Save raw JSON
    raw_path = os.path.join(OUTPUT_ROOT, f"{week_id}_raw.json")
    with open(raw_path, "w", encoding="utf-8") as f:
        import json
        json.dump(result, f, ensure_ascii=False, indent=2)

    # Render markdown summary
    markdown = render_markdown(result, week_id)
    md_path = os.path.join(OUTPUT_ROOT, f"{week_id}.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(markdown)

    logger.info("Weekly content saved: %s", md_path)

def confirm_and_run():
    """Prompt user for confirmation before generating weekly content."""
    print("\n=== Weekly Ikigai Content Toolkit ===")
    print("This will generate a weekly Ikigai analysis using the Gemini AI gateway.")
    print("It will create a markdown report and raw JSON for the current week.")
    resp = input("Do you agree to proceed? (y/N): ").strip().lower()
    if resp == 'y' or resp == 'yes':
        run_weekly_content()
    else:
        print("Operation cancelled by user.")

if __name__ == "__main__":
    confirm_and_run()
