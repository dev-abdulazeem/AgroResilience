import html
from datetime import datetime, timezone

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
          "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

GREEN = "#1b4d2e"
AMBER = "#d97706"


def _esc(value) -> str:
    return html.escape(str(value))


def _rainfall_bars(monthly_mm: list[float]) -> str:
    if not monthly_mm:
        return "<p>No rainfall data available.</p>"
    max_v = max(monthly_mm) or 1
    cells = []
    for m, v in zip(MONTHS, monthly_mm):
        h = int((v / max_v) * 90)
        cells.append(
            f'<td style="text-align:center;font-size:11px;vertical-align:bottom;padding:4px">'
            f'<div style="background:{GREEN};height:{max(h,2)}px;width:22px;margin:0 auto 4px"></div>'
            f"{m}<br>{v:.0f}mm</td>"
        )
    return f'<table style="border-collapse:collapse;margin:8px 0"><tr>{"".join(cells)}</tr></table>'


def render_report(farm: dict, run: dict | None, comparison: dict | None) -> str:
    ind = (run or {}).get("indicators") or {}
    rain = ind.get("rainfall", {})
    temp = ind.get("temperature", {})
    terrain = ind.get("terrain", {})
    as_of = ind.get("as_of", "—")
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    options_rows = ""
    if comparison:
        for opt in comparison["options"]:
            crit = opt["criteria_scores"]
            options_rows += f"""
            <tr>
              <td style="padding:8px;border:1px solid #ddd">
                <b>{_esc(opt['label'])}</b><br>{_esc(" → ".join(opt['rotation_sequence']))}
              </td>
              <td style="padding:8px;border:1px solid #ddd;font-size:22px;color:{GREEN}">
                <b>{opt['weighted_score']}</b>
              </td>
              <td style="padding:8px;border:1px solid #ddd;font-size:12px">
                Water {crit['water_saving']} · Soil {crit['soil_health']}<br>
                Income {crit['income']} · Erosion {crit['erosion_control']}<br>
                <span style="color:#666">Evidence: {_esc(", ".join(opt['evidence_used']))}</span>
              </td>
            </tr>"""

    gaps = (comparison or {}).get("data_gaps") or ind.get("data_gaps") or []
    gaps_html = "".join(f"<li>{_esc(g)}</li>" for g in gaps) or "<li>None recorded</li>"

    badge = (comparison or {}).get("status_badge", "DRAFT RULES · PENDING EXPERT REVIEW")

    return f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>AgroResilience Report — {_esc(farm['name'])}</title></head>
<body style="font-family:Georgia,serif;max-width:820px;margin:24px auto;color:#222">
  <h1 style="color:{GREEN};margin-bottom:2px">AgroResilience</h1>
  <p style="color:#666;margin-top:0">Rotation decisions backed by NASA Earth · Generated {now}</p>

  <h2 style="color:{GREEN}">Farm summary</h2>
  <table style="border-collapse:collapse;width:100%">
    <tr><td style="padding:4px 12px 4px 0;color:#666">Farm</td><td>{_esc(farm['name'])}</td></tr>
    <tr><td style="padding:4px 12px 4px 0;color:#666">State</td><td>{_esc(farm['state'])}</td></tr>
    <tr><td style="padding:4px 12px 4px 0;color:#666">Area</td><td>{farm['area_ha']} ha</td></tr>
    <tr><td style="padding:4px 12px 4px 0;color:#666">Evidence as of</td><td>{_esc(as_of)}</td></tr>
  </table>

  <h2 style="color:{GREEN}">NASA evidence</h2>
  <h3 style="margin-bottom:2px">Rainfall — {_esc(rain.get('source', '—'))}</h3>
  <p style="margin:2px 0;color:#666;font-size:12px">
    Scale: {_esc(rain.get('scale', '—'))} · Limit: {_esc(rain.get('limit', ''))}
  </p>
  {_rainfall_bars(rain.get('monthly_mm', []))}
  <p>Annual total: <b>{rain.get('annual_mm', '—')} mm</b>
     (wettest: {_esc(rain.get('wettest_month', '—'))}, driest: {_esc(rain.get('driest_month', '—'))})</p>

  <h3 style="margin-bottom:2px">Temperature — {_esc(temp.get('source', '—'))}</h3>
  <p>Mean annual: <b>{temp.get('mean_annual_c', '—')} °C</b>
     <span style="color:#666;font-size:12px">· Scale: {_esc(temp.get('scale', '—'))}
     · Limit: {_esc(temp.get('limit', ''))}</span></p>

  <h3 style="margin-bottom:2px">Terrain — {_esc(terrain.get('source', '—'))}</h3>
  <p>Mean elevation: <b>{terrain.get('elevation_m', '—')} m</b> ·
     Slope: <b>{terrain.get('slope_pct', '—')}% ({_esc(terrain.get('slope_class', '—'))})</b>
     <span style="color:#666;font-size:12px">· {_esc(terrain.get('limit', ''))}</span></p>

  <h2 style="color:{GREEN}">Rotation comparison</h2>
  <p style="background:#fdf3e3;border:1px solid {AMBER};padding:6px 10px;display:inline-block">
    <b>{_esc(badge)}</b></p>
  <table style="border-collapse:collapse;width:100%;margin-top:6px">
    <tr style="background:{GREEN};color:#fff">
      <th style="padding:8px;text-align:left">Rotation</th>
      <th style="padding:8px;text-align:left">Score</th>
      <th style="padding:8px;text-align:left">Criteria / evidence</th>
    </tr>
    {options_rows or '<tr><td colspan="3" style="padding:8px;border:1px solid #ddd">No comparison run yet.</td></tr>'}
  </table>
  <p style="font-size:12px;color:#666">{(comparison or {}).get('scoring_note', '')}</p>

  <h2 style="color:{GREEN}">Data gaps</h2>
  <ul>{gaps_html}</ul>

  <h2 style="color:{GREEN}">Local review</h2>
  <p>Confirm planting dates and inputs with a local expert before acting on these
     options. AgroResilience provides explainable evidence for local review;
     it does not guarantee yields or replace agricultural expertise.</p>

  <hr style="margin-top:32px">
  <p style="font-size:11px;color:#888">NASA POWER · GPM/IMERG · Landsat · MODIS/VIIRS
     · ECOSTRESS · SRTM · GRACE-FO</p>
</body></html>"""
