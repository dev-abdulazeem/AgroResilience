
import json
import os
import sys

import requests
from dotenv import load_dotenv

BASE = "https://appeears.earthdatacloud.nasa.gov/api"
load_dotenv()  # reads .env

username = os.getenv("EARTHDATA_USERNAME")
password = os.getenv("EARTHDATA_PASSWORD")
if not username or not password:
    print("FAIL: EARTHDATA_USERNAME or EARTHDATA_PASSWORD is missing from your .env file.")
    print("      Make sure the script is run from the folder that contains .env")
    sys.exit(1)

print(f"Logging in to AppEEARS as '{username}' ...")
try:
    r = requests.post(f"{BASE}/login", auth=(username, password), timeout=60)
except Exception as exc:
    print(f"FAIL: could not reach AppEEARS ({type(exc).__name__}). Check your internet connection.")
    sys.exit(1)

if r.status_code == 401:
    print("FAIL (401): username or password was rejected.")
    print("      Try signing in at https://urs.earthdata.nasa.gov with the same details.")
    sys.exit(1)
if r.status_code != 200:
    print(f"FAIL: login returned status {r.status_code}: {r.text[:200]}")
    sys.exit(1)

data = r.json()
token = data.get("token")
print("PASS: login worked.")
print(f"      token received: {'yes' if token else 'NO'}   expires: {data.get('expiration', 'unknown')}")

print("\nChecking the data products we plan to use ...")
r = requests.get(f"{BASE}/product", headers={"Authorization": f"Bearer {token}"}, timeout=60)
if r.status_code != 200:
    print(f"FAIL: product list returned status {r.status_code}: {r.text[:200]}")
    sys.exit(1)

products = r.json()
print(f"      AppEEARS offers {len(products)} products in total.")
wanted = {
    "MODIS vegetation (NDVI)": "MOD13",
    "VIIRS vegetation (NDVI)": "VNP13",
    "Landsat via HLS": "HLS",
    "SMAP soil moisture": "SPL3SMP",
    "ECOSTRESS": "ECO",
    "SRTM terrain": "SRTM",
}
items = products if isinstance(products, list) else list(products.values())
text = [json.dumps(p) for p in items]
for label, key in wanted.items():
    count = sum(1 for t in text if key in t)
    print(f"      {'found' if count else 'MISSING':8} {label}  ({count} matching products)")

print("\nAll good. Send the output above (it contains no secrets) back to Claude.")