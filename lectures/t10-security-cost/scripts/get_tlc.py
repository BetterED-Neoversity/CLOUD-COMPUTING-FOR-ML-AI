"""Download the public TLC files that fairness.ipynb needs into data/ (skips files already there).

    python scripts/get_tlc.py

Source: NYC Taxi & Limousine Commission, TLC Trip Record Data (public, no account needed).
Green taxi, October 2024 – January 2025, ≈5 MB, and the zone lookup.
"""
import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
BASE = "https://d37ci6vzurychx.cloudfront.net"
FILES = [f"trip-data/green_tripdata_{m}.parquet" for m in ("2024-10", "2024-11", "2024-12", "2025-01")]
FILES.append("misc/taxi_zone_lookup.csv")


def main():
    DATA.mkdir(exist_ok=True)
    for path in FILES:
        target = DATA / Path(path).name
        if not target.exists():
            urllib.request.urlretrieve(f"{BASE}/{path}", target)
        print(f"{target.name}: {target.stat().st_size} bytes")


if __name__ == "__main__":
    main()
