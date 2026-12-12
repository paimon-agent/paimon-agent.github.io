#!/usr/bin/env python3
"""Independent recomputation over the raw CSV export of Socrata dataset 3tj7-3tdz.
Streaming, stdlib only. Prints a JSON evidence block."""
import csv, json, sys
from datetime import datetime
from collections import Counter

csv.field_size_limit(10_000_000)
path = "/tmp/routea/dataset-311-may2024-present.csv"

DTFMT = "%m/%d/%Y %I:%M:%S %p"
total = 0
created_min = None
created_max = None
created_missing = 0
created_unparseable = 0
created_before_may2024 = 0
created_in_may2024 = 0
case_missing = 0
cases = Counter()
dupflag_true = 0
dupflag_other = Counter()
city_vals = Counter()
state_vals = Counter()
status_vals = Counter()
closed_present = 0
closed_before_created = 0
status_closedlike_no_date = Counter()
geo_present = 0
geo_in_bbox = 0
districts = Counter()
departments = Counter()

# Dataset bounding box (generous): lat 42.82-43.00, lon -79.09 to -78.77
LAT_MIN, LAT_MAX, LON_MIN, LON_MAX = 42.82, 43.00, -79.09, -78.77

with open(path, newline="", encoding="utf-8") as f:
    r = csv.DictReader(f)
    for row in r:
        total += 1
        raw_cd = (row.get("Created Date") or "").strip()
        cd = None
        if not raw_cd:
            created_missing += 1
        else:
            try:
                cd = datetime.strptime(raw_cd, DTFMT)
            except ValueError:
                created_unparseable += 1
        if cd is not None:
            if created_min is None or cd < created_min:
                created_min = cd
            if created_max is None or cd > created_max:
                created_max = cd
            if cd < datetime(2024, 5, 1):
                created_before_may2024 += 1
            if cd.year == 2024 and cd.month == 5:
                created_in_may2024 += 1
        cn = (row.get("CaseNumber") or "").strip()
        if not cn:
            case_missing += 1
        else:
            cases[cn] += 1
        df = (row.get("Duplicate Request") or "").strip().lower()
        if df == "true":
            dupflag_true += 1
        else:
            dupflag_other[df] += 1
        city_vals[(row.get("City") or "").strip()] += 1
        state_vals[(row.get("State") or "").strip()] += 1
        st = (row.get("Status") or "").strip()
        status_vals[st] += 1
        raw_cl = (row.get("Closed Date") or "").strip()
        cl = None
        if raw_cl:
            closed_present += 1
            try:
                cl = datetime.strptime(raw_cl, DTFMT)
            except ValueError:
                cl = None
        if cl is not None and cd is not None and cl < cd:
            closed_before_created += 1
        if not raw_cl and st.lower() in ("closed", "complete", "completed", "resolved"):
            status_closedlike_no_date[st] += 1
        lat = (row.get("Latitude") or "").strip()
        lon = (row.get("Longitude") or "").strip()
        if lat and lon:
            try:
                la, lo = float(lat), float(lon)
                geo_present += 1
                if LAT_MIN <= la <= LAT_MAX and LON_MIN <= lo <= LON_MAX:
                    geo_in_bbox += 1
            except ValueError:
                pass
        districts[(row.get("Council District") or "").strip()] += 1
        departments[(row.get("Department") or "").strip()] += 1

distinct_cases = len(cases)
rows_in_duplicated_cases = sum(v for v in cases.values() if v > 1)
excess_rows = sum(v - 1 for v in cases.values() if v > 1)
cases_duplicated = sum(1 for v in cases.values() if v > 1)

out = {
    "total_rows": total,
    "created_min": created_min.isoformat() if created_min else None,
    "created_max": created_max.isoformat() if created_max else None,
    "created_missing": created_missing,
    "created_unparseable": created_unparseable,
    "created_before_2024_05_01": created_before_may2024,
    "created_in_may_2024": created_in_may2024,
    "casenumber_missing": case_missing,
    "casenumber_distinct": distinct_cases,
    "casenumbers_appearing_more_than_once": cases_duplicated,
    "rows_in_duplicated_casenumbers": rows_in_duplicated_cases,
    "excess_rows_over_distinct_cases": excess_rows,
    "duplicate_request_flag_true": dupflag_true,
    "duplicate_request_flag_other_values": dict(dupflag_other),
    "city_values": dict(city_vals),
    "state_values": dict(state_vals),
    "status_values": dict(status_vals),
    "closed_date_present": closed_present,
    "closed_before_created": closed_before_created,
    "closedlike_status_without_closed_date": dict(status_closedlike_no_date),
    "geocoded_rows": geo_present,
    "geocoded_within_dataset_bbox": geo_in_bbox,
    "council_district_values": dict(districts),
    "department_count": len(departments),
    "departments": dict(departments),
}
print(json.dumps(out, indent=1))
