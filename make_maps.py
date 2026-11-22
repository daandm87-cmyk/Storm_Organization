"""Build the Storm Organization slider pages in docs/.

Default: the latest complete HRRR run, valid 18Z..03Z (the chase window),
full domain plus regional zooms. Each hour is computed once, then redrawn
for every region.

    python make_maps.py                          # latest run (GitHub Actions)
    python make_maps.py --run 2026-04-29T12      # replay a past day (calibration)
    python make_maps.py --hours 21,22,23 --regions index,texas
"""
from __future__ import annotations

import argparse
import datetime
import os
import time

from herbie import Herbie

from storm_org import compute_hour
from render import render_to_png
from slider import build_html

TARGET_HOURS_UTC = [18, 19, 20, 21, 22, 23, 0, 1, 2, 3]

# key -> (button label, extent [lon0, lon1, lat0, lat1])
REGIONS: dict[str, tuple[str, list[float]]] = {
    "index":       ("All", [-108.0, -78.0, 25.0, 49.0]),
    "texas":       ("Texas", [-107.0, -92.5, 25.0, 36.8]),
    "oklahoma":    ("Oklahoma", [-103.5, -93.5, 33.0, 37.5]),
    "kansas":      ("Kansas", [-103.0, -94.0, 36.5, 40.5]),
    "nebraska":    ("Nebraska", [-104.5, -94.5, 39.5, 43.5]),
    "dakotas":     ("Dakotas", [-104.5, -95.5, 42.0, 49.0]),
    "iowa":        ("Iowa", [-97.5, -89.5, 40.0, 44.0]),
    "ohio_valley": ("Ohio Valley", [-93.0, -81.5, 35.5, 41.8]),
    "southeast":   ("Southeast", [-95.0, -79.5, 29.0, 37.5]),
}


def latest_complete_run(search_hours: int = 8) -> datetime.datetime:
    """Newest HRRR run whose pressure file for max_fxx is already on AWS."""
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, minute=0, second=0, microsecond=0)
    for back in range(search_hours + 1):
        run = now - datetime.timedelta(hours=back)
        need = max_fxx_for(run)
        if need > 48 or (need > 18 and run.hour % 6 != 0):
            continue  # only 00/06/12/18Z runs go past 18 h
        try:
            if Herbie(date=run, model="hrrr", product="prs", fxx=need, verbose=False).grib:
                return run
        except Exception:
            pass
    raise RuntimeError("No complete HRRR run found in the last %d hours." % search_hours)


def window(run: datetime.datetime) -> list[datetime.datetime]:
    """Valid times 18Z..03Z for the chase day the run belongs to."""
    day = run.date() if run.hour >= 6 else run.date() - datetime.timedelta(days=1)
    out = []
    for h in TARGET_HOURS_UTC:
        d = day if h >= 12 else day + datetime.timedelta(days=1)
        out.append(datetime.datetime.combine(d, datetime.time(h)))
    return out


def max_fxx_for(run: datetime.datetime) -> int:
    return int((window(run)[-1] - run).total_seconds() // 3600)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", help="HRRR run as YYYY-MM-DDTHH (default: latest complete)")
    ap.add_argument("--hours", help="comma-separated valid hours UTC (default 18..03)")
    ap.add_argument("--regions", help="comma-separated region keys (default: all)")
    ap.add_argument("--out", default="docs")
    ap.add_argument("--data", default="./hrrr_data", help="GRIB download folder")
    args = ap.parse_args()

    global TARGET_HOURS_UTC
    if args.hours:
        TARGET_HOURS_UTC = [int(h) for h in args.hours.split(",")]

    if args.run:
        run = datetime.datetime.strptime(args.run, "%Y-%m-%dT%H")
    else:
        print("Looking for the newest complete HRRR run...")
        run = latest_complete_run()
    print(f"HRRR run {run:%Y-%m-%d %H} UTC")

    plan = [(t, int((t - run).total_seconds() // 3600)) for t in window(run)]
    plan = [(t, f) for t, f in plan if 0 <= f <= (48 if run.hour % 6 == 0 else 18)]
    if not plan:
        print("No hours of the chase window are left in this run.")
        return

    results = []
    for valid, fxx in plan:
        t0 = time.time()
        print(f"  {valid:%d %b %H}Z (F{fxx:02d}) ...", end=" ", flush=True)
        try:
            res = compute_hour(run, fxx, save_dir=args.data)
        except Exception as e:  # a missing file should not kill the whole run
            print(f"skipped ({type(e).__name__}: {e})")
            continue
        d = res.diagnostics
        print(f"{d['relevant_km']} km with a verdict (lines {d['lines_km']} / mixed {d['mixed_km']} / "
              f"discrete {d['discrete_km']}), {time.time() - t0:.0f}s")
        results.append((valid, fxx, res))
    if not results:
        print("Nothing computed.")
        return

    keys = args.regions.split(",") if args.regions else list(REGIONS)
    nav = {k: REGIONS[k][0] for k in keys}
    os.makedirs(args.out, exist_ok=True)
    for key in keys:
        name, extent = REGIONS[key]
        frames = [{"label": f"{valid:%a %H:%M UTC}  (F{fxx:02d})",
                   "png": render_to_png(res, run, fxx, extent, label=f"{valid:%a %d %b %Y  %H:%M UTC}"),
                   "diagnostics": res.diagnostics}
                  for valid, fxx, res in results]
        page = build_html(frames, run, key, nav)
        path = os.path.join(args.out, f"{key}.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page)
        print(f"  wrote {path} ({len(page) / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
