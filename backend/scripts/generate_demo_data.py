"""Regenerate the synthetic demo dataset.

Usage (from backend/):  python -m scripts.generate_demo_data
"""
from app.core.demo_data import DISCLAIMER, write_demo_files

if __name__ == "__main__":
    csv_path, truth_path = write_demo_files()
    print(DISCLAIMER)
    print(f"wrote {csv_path}")
    print(f"wrote {truth_path}")
