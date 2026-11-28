"""
DEMO indicators for pitches and development (no internet, instant).

Everything returned here is sample data. Every block is labelled DEMO so it can
never be mistaken for a real NASA measurement. The numbers are plausible for
Nigeria (wetter in the south, drier in the north, rain peaking July to September)
and are repeatable: the same farm location always gives the same values.
"""
import random
from datetime import date, timedelta

# Label stamped on every demo block so it can never pass as real NASA data.
DEMO_LABEL = "DEMO - sample data, not a NASA measurement"

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# Share of the yearly rain that falls in each month (adds up to 100)
RAIN_SHAPE = [0.0, 0.4, 2.0, 6.0, 11.0, 14.0, 18.0, 22.0, 16.0, 8.0, 2.0, 0.6]
TEMP_MEAN_C = [24.5, 27.0, 29.5, 30.5, 28.5, 26.5, 25.5, 25.0, 25.5, 26.5, 25.5, 24.0]
NDVI_MONTH = [0.20, 0.18, 0.20, 0.28, 0.42, 0.56, 0.66, 0.72, 0.70, 0.55, 0.35, 0.24]
MONTH_MID_DOY = [15, 45, 74, 105, 135, 166, 196, 227, 258, 288, 319, 349]


def _interp(x: float, xs: list[float], ys: list[float]) -> float:
    if x <= xs[0]:
        return ys[0]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            t = (x - xs[i - 1]) / (xs[i] - xs[i - 1])
            return ys[i - 1] + t * (ys[i] - ys[i - 1])
    return ys[-1]


def _slope_class(pct: float) -> str:
    if pct < 2:
        return "Flat"
    if pct < 8:
        return "Gentle"
    if pct < 16:
        return "Moderate"
    return "Steep"


def _stamp(as_of: str, scale: str = "n/a (demo)") -> dict:
    return {
        "as_of": as_of,
        "source": DEMO_LABEL,
        "scale": scale,
        "limit": "Sample values for demonstration only.",
        "demo": True,
    }


def demo_indicators(lat: float, lng: float, today: date | None = None) -> dict:
    """Rainfall, temperature, terrain and vegetation blocks, shaped like the real ones."""
    today = today or date.today()
    as_of = today.isoformat()
    rng = random.Random(f"{round(lat, 3)}:{round(lng, 3)}")  # same place -> same numbers

    # --- rainfall: drier towards the north ---
    annual = _interp(lat, [4.5, 6.5, 10.5, 12.0, 13.5], [2200, 1500, 1150, 850, 550])
    monthly_mm = [round(annual * s / 100, 1) for s in RAIN_SHAPE]
    rainfall = {
        "monthly_mm": monthly_mm,
        "annual_mm": round(sum(monthly_mm), 1),
        "wettest_month": MONTHS[monthly_mm.index(max(monthly_mm))],
        "driest_month": MONTHS[monthly_mm.index(min(monthly_mm))],
        **_stamp(as_of),
    }

    # --- temperature ---
    temperature = {
        "monthly_mean_c": TEMP_MEAN_C,
        "monthly_max_c": [round(t + 7.5, 1) for t in TEMP_MEAN_C],
        "mean_annual_c": round(sum(TEMP_MEAN_C) / 12, 1),
        **_stamp(as_of),
    }

    # --- terrain ---
    slope_pct = round(2.0 + rng.random() * 4.0, 1)
    terrain = {
        "elevation_m": round(_interp(lat, [4.5, 6.5, 9.0, 10.5, 12.0, 13.5], [30, 60, 400, 640, 500, 300]), 1),
        "slope_pct": slope_pct,
        "slope_class": _slope_class(slope_pct),
        **_stamp(as_of),
    }

    # --- vegetation (NDVI): 23 sixteen-day composites over the last year ---
    wet = min(1.25, max(0.7, rainfall["annual_mm"] / 1150))
    mids = [d - 365 for d in MONTH_MID_DOY] + MONTH_MID_DOY + [d + 365 for d in MONTH_MID_DOY]
    vals = NDVI_MONTH * 3
    series = []
    for k in range(22, -1, -1):
        day = today - timedelta(days=16 * k)
        base = _interp(day.timetuple().tm_yday, mids, vals)
        ndvi = 0.15 + (base - 0.15) * wet + rng.uniform(-0.025, 0.025)
        series.append({"date": day.isoformat(), "ndvi": round(min(0.9, max(0.05, ndvi)), 3)})
    values = [p["ndvi"] for p in series]
    peak = max(series, key=lambda p: p["ndvi"])
    vegetation = {
        "series": series,
        "n_observations": len(series),
        "n_composites_requested": len(series),
        "mean_ndvi": round(sum(values) / len(values), 3),
        "min_ndvi": min(values),
        "peak_ndvi": peak["ndvi"],
        "peak_date": peak["date"],
        "latest": series[-1],
        "observation_dates": [p["date"] for p in series],
        "point": {"lat": round(lat, 5), "lng": round(lng, 5)},
        **_stamp(as_of, "n/a (demo)"),
    }
    return {"rainfall": rainfall, "temperature": temperature, "terrain": terrain, "vegetation": vegetation}