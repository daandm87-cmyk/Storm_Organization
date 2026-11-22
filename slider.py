"""Self-contained HTML slider page (PNGs embedded), same look as Tornado Visibility."""
from __future__ import annotations

import base64
import html
import json


def build_html(frames: list[dict], run_time, region_name: str, regions: dict[str, str]) -> str:
    frames_js = [{
        "label": f["label"],
        "src": "data:image/png;base64," + base64.b64encode(f["png"]).decode("ascii"),
        "d": f["diagnostics"],
    } for f in frames]
    title = f"HRRR {run_time:%Y-%m-%d %H} UTC: Storm Organization (discrete vs lines)"
    nav = " ".join(
        f'<a href="{key}.html" class="{"on" if key == region_name else ""}">{html.escape(label)}</a>'
        for key, label in regions.items())

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  body {{ margin: 0; background: #1a1a1a; color: #ddd;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
    display: flex; flex-direction: column; align-items: center; padding: 16px; box-sizing: border-box; }}
  h1 {{ font-size: 1.1em; margin: 0 0 10px 0; font-weight: 500; text-align: center; }}
  nav {{ margin-bottom: 12px; display: flex; flex-wrap: wrap; gap: 6px; justify-content: center; }}
  nav a {{ color: #ccc; text-decoration: none; border: 1px solid #444; border-radius: 4px; padding: 4px 10px; font-size: .9em; }}
  nav a.on, nav a:hover {{ background: #3a3a3a; color: #fff; }}
  .wrap {{ width: 100%; max-width: 1400px; }}
  #frame {{ width: 100%; height: auto; display: block; background: #fff; border-radius: 4px; }}
  #controls {{ margin-top: 14px; display: flex; align-items: center; gap: 16px; }}
  #slider {{ flex: 1; }}
  #frame-label {{ min-width: 200px; text-align: center; font-variant-numeric: tabular-nums;
    background: #2a2a2a; padding: 8px 12px; border-radius: 4px; }}
  button {{ background: #2a2a2a; color: #ddd; border: 1px solid #444; padding: 8px 14px;
    border-radius: 4px; cursor: pointer; font-size: .95em; }}
  button:hover {{ background: #3a3a3a; }}
  button.playing {{ background: #5a3a1a; border-color: #8a6a3a; }}
  #diagnostics {{ margin-top: 12px; font-family: ui-monospace, Consolas, monospace; font-size: .85em;
    color: #aaa; background: #222; padding: 10px 14px; border-radius: 4px; white-space: pre; overflow-x: auto; }}
  .about {{ margin-top: 12px; background: #222; border-radius: 4px; padding: 12px 16px; font-size: .9em; line-height: 1.5; color: #bbb; }}
  .about b {{ color: #ddd; }}
  .sw {{ display: inline-block; width: .8em; height: .8em; border-radius: 50%; vertical-align: -1px; margin-right: 3px; }}
</style>
</head>
<body>
<h1>{html.escape(title)}</h1>
<nav>{nav}</nav>
<div class="wrap">
  <img id="frame" alt="Storm organization map">
  <div id="controls">
    <button id="play">&#9654; Play</button>
    <input type="range" id="slider" min="0" max="{len(frames_js) - 1}" value="0" step="1">
    <div id="frame-label"></div>
  </div>
  <div id="diagnostics"></div>
  <div class="about">
    <b>How to read it.</b> Lines on the map are boundaries HRRR shows (fronts, drylines, troughs), found as
    the lines of strongest surface convergence. Each is coloured by the SPC <i>mode parameter</i>
    of Dial &amp; Racy (SPC): storms that form on a boundary tend to <b>stay discrete</b> when the
    2-6 km mean wind (2-8 km for storm tops above 9 km) crosses the boundary at a larger angle and the
    shear in that layer has a strong component across the boundary, and tend to <b>form lines</b> when
    that flow and shear run along the boundary and convergence is strong.<br>
    <span class="sw" style="background:#0072B2"></span>lines likely (M &lt; 1) &nbsp;
    <span class="sw" style="background:#CC79A7"></span>mixed &nbsp;
    <span class="sw" style="background:#E69F00"></span>discrete likely (M &ge; 1.8) &nbsp;
    <span class="sw" style="background:#8f8f8f"></span>boundary without a verdict (no surface-based CAPE,
    capped, or 0-6 km shear under 30 kt: outside what the study covered). Arrows: 2-6/2-8 km shear.<br>
    <b>Limits.</b> The study had 37 cases and only covers storms forming <i>on</i> a boundary, not in the
    open warm sector. Cold fronts lean toward lines more than this geometry alone suggests; drylines and
    pre-frontal troughs lean discrete. Strong forcing can turn storms linear anyway. Use it as one input.
  </div>
</div>
<script>
const FRAMES = {json.dumps(frames_js)};
const img = document.getElementById('frame'), slider = document.getElementById('slider');
const label = document.getElementById('frame-label'), diag = document.getElementById('diagnostics');
const playBtn = document.getElementById('play');
const n = (v, d=1) => (v === null || Number.isNaN(v)) ? '  n/a' : v.toFixed(d).padStart(6);
let timer = null;
function show(i) {{
  const f = FRAMES[i]; img.src = f.src; label.textContent = f.label; const d = f.d;
  diag.textContent =
    `Boundaries with a verdict: ${{d.relevant_km.toLocaleString()}} km   ` +
    `(lines ${{d.lines_km.toLocaleString()}} / mixed ${{d.mixed_km.toLocaleString()}} / discrete ${{d.discrete_km.toLocaleString()}} km)\\n` +
    `Median on those:  M ${{n(d.m_median, 2)}}   angle ${{n(d.angle_median, 0)}} deg   ` +
    `normal shear ${{n(d.shear_n_median)}} m/s   convergence ${{n(d.conv_median)}} e-5/s\\n` +
    `2-8 km layer used on ${{n(d.tall_layer_pct, 0)}} % of them   MLCAPE max ${{n(d.mlcape_max, 0)}} J/kg   ` +
    `refc max ${{n(d.refc_max)}} dBZ`;
}}
slider.addEventListener('input', () => show(+slider.value));
playBtn.addEventListener('click', () => {{
  if (timer) {{ clearInterval(timer); timer = null; playBtn.innerHTML = '&#9654; Play'; playBtn.classList.remove('playing'); return; }}
  playBtn.innerHTML = '&#10074;&#10074; Pause'; playBtn.classList.add('playing');
  timer = setInterval(() => {{ slider.value = (+slider.value + 1) % FRAMES.length; show(+slider.value); }}, 800);
}});
document.addEventListener('keydown', e => {{
  if (e.key === 'ArrowRight') slider.value = Math.min(+slider.value + 1, FRAMES.length - 1);
  else if (e.key === 'ArrowLeft') slider.value = Math.max(+slider.value - 1, 0);
  else return;
  show(+slider.value);
}});
show(0);
</script>
</body>
</html>
"""
