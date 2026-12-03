"""Will the validator fit into the memory of the function? Offline, on the files in data/.

    python scripts/memory_check.py data/green_tripdata_2024-12.parquet [--memory-mb 1024]

pandas memory_usage(deep=True) of the whole file is the upper bound of what a
row-by-row tool would hold; the rule of the course is a margin of ×2-3 below the
memory of the function. DuckDB, which the validator uses, streams the file and
needs less.
"""
import argparse
from pathlib import Path

import duckdb


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+")
    parser.add_argument("--memory-mb", type=int, default=1024)
    args = parser.parse_args()
    for name in args.files:
        df = duckdb.connect().execute(f"SELECT * FROM '{name}'").df()
        mb = df.memory_usage(deep=True).sum() / 1024 / 1024
        size = Path(name).stat().st_size / 1024 / 1024
        verdict = "fits" if mb * 3 <= args.memory_mb else "too close: shards or a Processing job"
        print(f"{Path(name).name}: {len(df)} rows, file {size:.1f} MB, DataFrame {mb:.1f} MB, "
              f"×3 = {mb * 3:.0f} MB of {args.memory_mb} MB — {verdict}")


if __name__ == "__main__":
    main()
