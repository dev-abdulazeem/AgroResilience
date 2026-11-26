import math
from functools import lru_cache  # added

import numpy as np
import srtm

M_PER_DEG = 111_320.0  # metres per degree of latitude (and of longitude at the equator)


@lru_cache(maxsize=1)  # added: build the SRTM reader once and reuse it across requests
def _get_data():
    return srtm.get_data()


# Slope classes matching the UI Terrain card (percent grade)
def slope_class(pct: float) -> str:
    if pct < 2:
        return "Flat"
    if pct < 8:
        return "Gentle"
    if pct < 16:
        return "Moderate"
    return "Steep"


def _sample_grid(
    lat_min: float, lat_max: float, lng_min: float, lng_max: float, step: float = 0.0005
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Sample SRTM elevation on a regular grid over the bounding box.
    Always at least 3 x 3 points, so even a very small farm has a valid gradient.
    Missing elevations are NaN (never treated as sea level).
    """
    data = _get_data()  # changed from srtm.get_data()
    n_lat = max(3, int((lat_max - lat_min) / step) + 1)
    n_lng = max(3, int((lng_max - lng_min) / step) + 1)
    lats = np.linspace(lat_min, lat_max, n_lat)
    lngs = np.linspace(lng_min, lng_max, n_lng)

    grid = np.full((n_lat, n_lng), np.nan)
    for i, lat in enumerate(lats):
        for j, lng in enumerate(lngs):
            elev = data.get_elevation(float(lat), float(lng))
            if elev is not None:
                grid[i, j] = elev
    return lats, lngs, grid


def terrain_summary(boundary_geojson: dict) -> dict:
    """
    SRTM terrain over the farm polygon bbox: mean elevation and dominant
    slope class. Feeds the runoff/erosion susceptibility proxy.
    """
    geom = boundary_geojson.get("geometry", boundary_geojson)  # added: accepts a Feature or a bare Polygon
    ring = geom["coordinates"][0]
    lngs_pts = [pt[0] for pt in ring]
    lats_pts = [pt[1] for pt in ring]
    lat_min, lat_max = min(lats_pts), max(lats_pts)
    lng_min, lng_max = min(lngs_pts), max(lngs_pts)

    lats, lngs, grid = _sample_grid(lat_min, lat_max, lng_min, lng_max)

    if np.isnan(grid).all():
        raise ValueError("No SRTM elevation data for this location")
    # fill the odd missing cell with the mean so one gap does not fake a cliff
    grid = np.where(np.isnan(grid), np.nanmean(grid), grid)

    # Grid spacing in metres, from the ACTUAL sampling step
    mid_lat = (lat_min + lat_max) / 2
    dlat_m = abs(lats[1] - lats[0]) * M_PER_DEG
    dlon_m = abs(lngs[1] - lngs[0]) * M_PER_DEG * math.cos(math.radians(mid_lat))
    if dlat_m == 0 or dlon_m == 0:
        raise ValueError("Farm boundary is too small to measure slope")

    mean_elev_m = float(np.mean(grid))
    dz_dlat, dz_dlon = np.gradient(grid, dlat_m, dlon_m)
    slope_pct = float(np.mean(np.sqrt(dz_dlat**2 + dz_dlon**2)) * 100)

    return {
        "elevation_m": round(mean_elev_m, 1),
        "slope_pct": round(slope_pct, 1),
        "slope_class": slope_class(slope_pct),
        "source": "SRTM",
        "scale": "~30 m",
        "limit": "Slope is a risk proxy, not measured soil loss.",
    }