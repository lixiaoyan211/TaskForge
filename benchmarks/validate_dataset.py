"""Offline checksum, split, privacy, fault-target and independent-answer validation."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentloop.benchmark_dataset import validate_dataset  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", default="benchmarks/v2/tasks.json")
    args = parser.parse_args()
    print(json.dumps(validate_dataset(args.catalog), ensure_ascii=False))
