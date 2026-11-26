import httpx

POWER_BASE = "https://power.larc.nasa.gov/api/temporal/climatology/point"

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


async def fetch_power_climatology(lat: float, lng: float) -> dict:
    """
    NASA POWER monthly climatology for a point.
    Rainfall (PRECTOTCORR, mm/day) is converted to mm/month so the chart
    matches the UI's seasonal bars.
    """
    params = {
        "parameters": "PRECTOTCORR,T2M,T2M_MAX",
        "community": "AG",
        "longitude": lng,
        "latitude": lat,
        "format": "JSON",
    }
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(POWER_BASE, params=params)
        resp.raise_for_status()
        data = resp.json()

    p = data["properties"]["parameter"]

    rainfall_mm_day = [p["PRECTOTCORR"][m] for m in MONTHS]
    rainfall_mm_month = [
        round(r * d, 1) for r, d in zip(rainfall_mm_day, DAYS_IN_MONTH)
    ]

    return {
        "rainfall": {
            "monthly_mm": rainfall_mm_month,
            "annual_mm": round(sum(rainfall_mm_month), 1),
            "wettest_month": MONTHS[rainfall_mm_month.index(max(rainfall_mm_month))].title(),
            "driest_month": MONTHS[rainfall_mm_month.index(min(rainfall_mm_month))].title(),
            "source": "GPM/IMERG via NASA POWER",
            "scale": "~10 km grid",
            "limit": "Satellite estimate, not a gauge at your field.",
        },
        "temperature": {
            "monthly_mean_c": [round(p["T2M"][m], 1) for m in MONTHS],
            "monthly_max_c": [round(p["T2M_MAX"][m], 1) for m in MONTHS],
            "mean_annual_c": round(p["T2M"]["ANN"], 1),
            "source": "NASA POWER",
            "scale": "Gridded regional",
            "limit": "Not a farm weather station.",
        },
    }