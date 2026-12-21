"""Central configuration and business definitions for Zippto Night Owl."""
from __future__ import annotations

from pathlib import Path
import pandas as pd

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
REPORTS_DIR = PROJECT_ROOT / "reports"
SQL_DIR = PROJECT_ROOT / "sql"
SCREENSHOTS_DIR = PROJECT_ROOT / "screenshots"

for _d in (PROCESSED_DIR, REPORTS_DIR, SCREENSHOTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Business definitions (consistent across Python, SQL, and Dashboard)
TIMEZONE = "Asia/Kolkata"
LAUNCH_TIMESTAMP_IST = pd.Timestamp("2026-09-28 00:00:00", tz=TIMEZONE)
NIGHT_START_HOUR = 0
NIGHT_END_HOUR_EXCL = 4  # Night: 00:00:00 <= IST time < 04:00:00
ANALYSIS_START_DATE = "2026-08-03"  # Week 1 Monday
ANALYSIS_END_DATE = "2026-11-22"    # Week 16 Sunday (56 nights post-launch)
TOTAL_WEEKS = 16
POST_LAUNCH_NIGHTS = 56  # 2026-09-28 to 2026-11-22 inclusive

# Reproducible random seed for bootstrap / resampling
RANDOM_SEED = 42
BOOTSTRAP_ITERATIONS = 5000

# Documented city normalization mapping (all 13 raw variants -> 4 canonical cities)
CITY_NORMALIZATION_MAP: dict[str, str] = {
    "bengaluru": "Bengaluru",
    "bangalore": "Bengaluru",
    "blr": "Bengaluru",
    "mumbai": "Mumbai",
    "bombay": "Mumbai",
    "gurugram": "Gurugram",
    "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad",
    "hyd": "Hyderabad",
}

CANONICAL_CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]

HOUR_BANDS = [
    (0, 4, "Night (00-04)"),
    (4, 8, "Early Morning (04-08)"),
    (8, 12, "Morning (08-12)"),
    (12, 16, "Afternoon (12-16)"),
    (16, 20, "Evening (16-20)"),
    (20, 24, "Late Evening (20-24)"),
]

# Design / financial color semantics
COLORS = {
    "primary": "#1E3A5F",      # Deep Slate Navy
    "accent": "#0EA5A4",       # Teal
    "night": "#312E81",        # Indigo (Night)
    "day": "#D97706",          # Amber (Day)
    "positive": "#059669",     # Emerald (Profit)
    "negative": "#DC2626",     # Crimson (Loss)
    "neutral": "#64748B",      # Slate Gray
    "bg_light": "#F8FAFC",
}
