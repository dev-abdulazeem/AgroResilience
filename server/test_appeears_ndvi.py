

import asyncio
import os
import sys
import time

from dotenv import load_dotenv

load_dotenv()

from app.services.nasa.appeears import AppEEARSClient, AppEEARSError  # noqa: E402
from app.services.nasa.vegetation import NDVI_PRODUCT, fetch_ndvi  # noqa: E402

LAT, LNG = 10.5105, 7.4406  # near Kaduna, Nigeria (same area as the test farm)
MAX_WAIT_SECONDS = 2400     # 40 minutes

username = os.getenv("EARTHDATA_USERNAME")
password = os.getenv("EARTHDATA_PASSWORD")
if not username or not password:
    print("FAIL: EARTHDATA_USERNAME or EARTHDATA_PASSWORD is missing from .env")
    sys.exit(1)


async def main() -> int:
    client = AppEEARSClient(username, password, poll_seconds=10, max_wait_seconds=MAX_WAIT_SECONDS)
    started = time.time()
    state = {"status": None, "last_print": 0.0}

    def elapsed() -> str:
        return f"{int(time.time() - started) // 60} min {int(time.time() - started) % 60:02d} s"

    def on_task_id(task_id: str) -> None:
        print(f"   NASA accepted the request. Task id: {task_id}")
        print("   (You can also see it on the AppEEARS website, under Explore.)")

    def on_status(status: str) -> None:
        changed = status != state["status"]
        if changed or time.time() - state["last_print"] >= 60:
            note = "" if changed else "  (still waiting)"
            print(f"   [{elapsed()}] NASA says: {status}{note}")
            state["status"] = status
            state["last_print"] = time.time()

    print(f"Asking NASA for {NDVI_PRODUCT} greenness at lat {LAT}, lng {LNG} ...")
    try:
        result = await fetch_ndvi(client, LAT, LNG, on_status=on_status, on_task_id=on_task_id)
    except AppEEARSError as exc:
        print(f"\nFAIL after {elapsed()}: {exc}")
        return 1
    except Exception as exc:
        print(f"\nFAIL: unexpected {type(exc).__name__}: {exc}")
        return 1

    print(f"\nPASS: got NDVI data in {elapsed()}")
    print(f"   usable observations : {result['n_observations']} of {result['n_composites_requested']} dates")
    print(f"   average NDVI        : {result['mean_ndvi']}")
    print(f"   greenest            : {result['peak_ndvi']} on {result['peak_date']}")
    print(f"   most recent         : {result['latest']}")
    print(f"   source / scale      : {result['source']} / {result['scale']}")
    print("   first 3 points      :", result["series"][:3])
    print("   last 3 points       :", result["series"][-3:])
    print("\nAll good. Send this output back to Claude (it contains no secrets).")
    return 0


sys.exit(asyncio.run(main()))
