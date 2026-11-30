"""Verify the development-approved implementation before/after held-out experiments."""
import argparse
import hashlib
import json
import os
import platform
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FREEZE = "benchmarks/freezes/v2.0.1-dev-d9179eae.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", default=DEFAULT_FREEZE)
    args = parser.parse_args()
    path = ROOT / args.freeze
    frozen = json.loads(path.read_text("utf-8"))
    failures = []
    for name, expected in frozen["files"].items():
        source = (ROOT / name).resolve()
        if not source.is_relative_to(ROOT) or not source.is_file():
            failures.append("Missing or unsafe frozen file: " + name)
        elif hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            failures.append("Changed frozen file: " + name)
    actual_sources = {str(p.relative_to(ROOT)).replace("\\", "/")
                      for pattern in frozen["source_patterns"] for p in ROOT.glob(pattern)}
    if actual_sources != set(frozen["source_files"]):
        failures.append("Frozen source file set changed")
    load_dotenv(ROOT / ".env")
    for variable, expected in frozen["model_environment"].items():
        value = os.getenv(variable)
        if variable == "DEEPSEEK_THINKING":
            value = value or "disabled"
        if variable == "DEEPSEEK_BASE_URL":
            value = (value or "https://api.deepseek.com").rstrip("/")
        if variable in {"INPUT_RMB_PER_MILLION", "OUTPUT_RMB_PER_MILLION"}:
            try:
                value = float(value)
            except (ValueError, TypeError):
                value = None
        if value != expected:
            failures.append("Changed model setting: " + variable)
    if platform.python_version() != frozen["environment"]["python_version"]:
        failures.append("Python version differs from the freeze")
    if not os.getenv("DEEPSEEK_API_KEY"):
        failures.append("API key is not configured (value is never printed)")
    if failures:
        print(json.dumps({"passed": False, "failures": failures}, ensure_ascii=False))
        return 1
    print(json.dumps({"passed": True, "freeze_id": frozen["freeze_id"],
                      "files_checked": len(frozen["files"]), "api_requests_sent": 0}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
