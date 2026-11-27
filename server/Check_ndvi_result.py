# check_ndvi_result.py
# Collects a vegetation (NDVI) request that NASA already finished (you got their email),
# and shows what is inside, using the same code the server uses.
#
# Run from your `server` folder (same place as .env). Two ways:
#
#   A) Let the script find your finished request on NASA's server:
#          python check_ndvi_result.py
#
#   B) Use a results file you downloaded yourself from the AppEEARS website
#      (Explore -> your request -> Download -> the file ending in -results.csv).
#      Save it in the server folder, then:
#          python check_ndvi_result.py my-results-file.csv
#
# It never prints your password or token.

import asyncio
import csv
import os
import sys

from dotenv import load_dotenv

load_dotenv()

from app.services.nasa.appeears import AppEEARSClient, AppEEARSError  # noqa: E402
from app.services.nasa.vegetation import NDVI_PRODUCT, summarize_ndvi  # noqa: E402


def show(rows: list[dict]) -> int:
    print(f"   table has {len(rows)} rows. Column names:")
    for name in rows[0].keys():
        print(f"      {name}")
    lat, lng = float(rows[0].get("Latitude", 0) or 0), float(rows[0].get("Longitude", 0) or 0)
    try:
        # "NDVI" and "reliability" match the end of the real column names
        result = summarize_ndvi(rows, "NDVI", "reliability", NDVI_PRODUCT, lat, lng)
    except AppEEARSError as exc:
        print(f"\nFAIL while reading the table: {exc}")
        print("Send the column names above back to Claude.")
        return 1
    print("\nPASS: the table was read correctly")
    print(f"   usable observations : {result['n_observations']} of {result['n_composites_requested']} dates")
    print(f"   average NDVI        : {result['mean_ndvi']}")
    print(f"   greenest            : {result['peak_ndvi']} on {result['peak_date']}")
    print(f"   least green         : {result['min_ndvi']}")
    print(f"   most recent         : {result['latest']}")
    print("   first 3 points      :", result["series"][:3])
    print("   last 3 points       :", result["series"][-3:])
    print("\nAll good.  this output (it contains no secrets).")
    return 0


async def from_nasa() -> int:
    username, password = os.getenv("EARTHDATA_USERNAME"), os.getenv("EARTHDATA_PASSWORD")
    if not username or not password:
        print("FAIL: EARTHDATA_USERNAME or EARTHDATA_PASSWORD is missing from .env")
        return 1
    client = AppEEARSClient(username, password)
    try:
        tasks = await client.list_tasks()
        print(f"Your AppEEARS requests ({len(tasks)} found):")
        for t in tasks:
            print(f"   {t.get('status', '?'):10} {t.get('task_name', '?')}   id={t.get('task_id', '?')}")
        mine = [t for t in tasks
                if str(t.get("task_name", "")).startswith("agroresilience-ndvi")
                and str(t.get("status", "")).lower() == "done"]
        if not mine:
            print("\nNo finished 'agroresilience-ndvi' request found yet.")
            print("Use method B instead: download the results file from the AppEEARS website.")
            return 1
        chosen = mine[0]
        print(f"\nCollecting: {chosen['task_name']}")
        rows = await client.task_rows(chosen["task_id"])
    except AppEEARSError as exc:
        print(f"\nFAIL: {exc}")
        return 1
    return show(rows)


def from_file(path: str) -> int:
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        print("FAIL: that file has no rows")
        return 1
    return show(rows)


if len(sys.argv) > 1:
    sys.exit(from_file(sys.argv[1]))
sys.exit(asyncio.run(from_nasa()))