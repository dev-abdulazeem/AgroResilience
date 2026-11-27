"""
Vegetation greenness (NDVI) from MODIS, fetched through NASA AppEEARS.

NDVI is a number from about -0.2 to 1.0: higher means greener, denser plants.
"""
from datetime import date, timedelta

from app.services.nasa.appeears import AppEEARSClient, AppEEARSError

NDVI_PRODUCT = "MOD13Q1.061"  # Terra MODIS, 250 m, 16-day composite
VALID_NDVI = (-0.2, 1.0)      # anything outside is a "no data" fill value
GOOD_RELIABILITY = {0.0, 1.0}  # 0 = good data, 1 = marginal; 2 = snow/ice, 3 = cloudy, -1 = no data


def _to_float(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None  # drop NaN


def summarize_ndvi(rows: list[dict], ndvi_layer: str, quality_layer: str | None,
                   product: str, lat: float, lng: float) -> dict:
    """Turn the raw AppEEARS table into a clean NDVI time series plus a short summary."""
    if not rows:
        raise AppEEARSError("AppEEARS returned an empty NDVI table")
    header = list(rows[0].keys())
    ndvi_col = next((c for c in header if c.endswith(ndvi_layer)), None)
    if ndvi_col is None:
        raise AppEEARSError("NDVI column not found in the AppEEARS results")
    quality_col = next((c for c in header if quality_layer and c.endswith(quality_layer)), None)

    series = []
    for row in rows:
        value = _to_float(row.get(ndvi_col))
        if value is None or not (VALID_NDVI[0] <= value <= VALID_NDVI[1]):
            continue
        if quality_col is not None:
            reliability = _to_float(row.get(quality_col))
            if reliability not in GOOD_RELIABILITY:
                continue
        series.append({"date": row["Date"], "ndvi": round(value, 3)})
    series.sort(key=lambda p: p["date"])

    if not series:
        raise AppEEARSError("No usable NDVI observations (every date was cloudy or had no data)")

    values = [p["ndvi"] for p in series]
    peak = max(series, key=lambda p: p["ndvi"])
    return {
        "series": series,
        "n_observations": len(series),
        "n_composites_requested": len(rows),
        "mean_ndvi": round(sum(values) / len(values), 3),
        "min_ndvi": min(values),
        "peak_ndvi": peak["ndvi"],
        "peak_date": peak["date"],
        "latest": series[-1],
        "observation_dates": [p["date"] for p in series],
        "point": {"lat": round(lat, 5), "lng": round(lng, 5)},
        "as_of": date.today().isoformat(),
        "source": f"MODIS Terra {product} via NASA AppEEARS",
        "scale": "250 m pixel at the farm centre (16-day composite)",
        "limit": "One pixel at the farm centre, not an average of the farm; clouds hide some dates.",
    }


async def fetch_ndvi(client: AppEEARSClient, lat: float, lng: float, *,
                     days: int = 365, product: str = NDVI_PRODUCT, on_status=None,
                     on_task_id=None) -> dict:
    layer_names = await client.layer_names(product)
    ndvi_layer = next((n for n in layer_names if n.upper().endswith("NDVI")), None)
    if ndvi_layer is None:
        raise AppEEARSError(f"No NDVI layer found in {product}")
    quality_layer = next((n for n in layer_names if "reliability" in n.lower()), None)

    end = date.today()
    start = end - timedelta(days=days)
    rows = await client.point_rows(
        name=f"agroresilience-ndvi-{end.isoformat()}",
        lat=lat, lng=lng, product=product,
        layers=[ndvi_layer] + ([quality_layer] if quality_layer else []),
        start=start, end=end, on_status=on_status, on_task_id=on_task_id,
    )
    return summarize_ndvi(rows, ndvi_layer, quality_layer, product, lat, lng)
