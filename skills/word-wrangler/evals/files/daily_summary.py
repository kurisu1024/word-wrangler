"""Add one row to summary.csv for a day. Usage: daily_summary.py 2026-11-21"""
import csv
import sys

MM_PER_TIP = 0.2

day = sys.argv[1]
with open("data/%s.csv" % day) as handle:
    rows = list(csv.DictReader(handle))

temps = [float(row["temp_c"]) for row in rows]
tips = sum(int(row["rain_tips"]) for row in rows)

with open("summary.csv", "a") as handle:
    handle.write("%s,%.1f,%.1f,%.1f\n" % (day, max(temps), min(temps), tips * MM_PER_TIP))
