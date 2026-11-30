"""Build V2 separately; legacy V1 assets stay intact."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from benchmarks.generators.suite import generate  # noqa: E402


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(Path(__file__).resolve().parent / "v2"))
    args = parser.parse_args()
    print(generate(args.output))
