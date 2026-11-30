import json
import os
import re
from datetime import datetime
from uuid import uuid4
from config import OUTPUT_FILE, RESPONSES_FILE, FINALIZED_DIR

# Ensure output files exist
for path, default in [(OUTPUT_FILE, []), (RESPONSES_FILE, [])]:
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(default, fh, indent=2)


def save_history(entry: dict):
    try:
        with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = []
    data.append(entry)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def save_finalized_template(final_template: dict) -> tuple[str, str]:
    template_id = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid4().hex[:8]}"
    os.makedirs(FINALIZED_DIR, exist_ok=True)
    file_path = os.path.join(FINALIZED_DIR, f"template_{template_id}.json")

    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(final_template, f, ensure_ascii=False, indent=2)

    save_history({
        "timestamp": datetime.now().isoformat(),
        "action": "finalize",
        "path": file_path,
        "template": final_template
    })

    return template_id, file_path


def load_finalized_template(template_id: str) -> tuple[dict | None, str | None]:
    """Load a finalized template JSON by ID without modifying it."""
    tid = (template_id or "").strip()
    if not tid or not re.fullmatch(r"[A-Za-z0-9_-]+", tid):
        return None, "not_found"

    file_path = os.path.join(FINALIZED_DIR, f"template_{tid}.json")
    if not os.path.exists(file_path):
        return None, "not_found"

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None, "corrupted"
        return data, None
    except Exception:
        return None, "corrupted"


