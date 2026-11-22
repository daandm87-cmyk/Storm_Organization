# Storm Organization: project context

Daan's (downburstdaan.com, storm chaser) HRRR tool: boundaries coloured by
whether storms forming on them stay discrete or become lines, using the SPC
mode parameter of Dial & Racy. Built 2026-11-22. Sister project of
Tornado Visibility (C:\Tornado_Visibility), which uses "storm mode" for
LP/Classic/HP; this one is about organization (discrete vs linear). Keep the
names apart.

**The user is red-green colourblind.** Never use red/green opposition. Current
colours are Okabe-Ito: lines #0072B2, mixed #CC79A7, discrete #E69F00.

## Files

| File | Role |
|---|---|
| `storm_org.py` | `load_fields()` (Herbie subset download), `compute_hour()` (boundaries, environment, M). All tunables at the top. |
| `render.py` | `render_hour()` / `render_to_png()`: map in HRRR's Lambert projection. |
| `slider.py` | `build_html()`: self-contained dark slider page with region nav and explanation. |
| `make_maps.py` | CLI: picks the run, computes 18Z-03Z once, renders `docs/<region>.html`. `--run`, `--hours`, `--regions`. |
| `.github/workflows/render.yml` | `workflow_dispatch` (optional `run` input), pip + Python 3.14, commits `docs/`. |

## Verified facts (don't re-derive)

- Paper read in full (SPC preprint `publications/dial/modevolu.pdf`): layers 2-6 km,
  or 2-8 km when tops > 9 km AGL; M = (A/25 x S/13)/(C/9); lines 75th pct M 0.83,
  cells 25th pct 1.80; 37 cases fall 2003-summer 2004; inclusion: surface-based storms
  on a synoptic boundary with 0-6 km shear >= 30 kt.
- HRRR fields via cfgrib names: u10/v10, orog (HGT:surface), lsm (LAND), cape/cin with
  typeOfLevel pressureFromGroundLayer (90-0 mb = MLCAPE), gh at typeOfLevel `equilibrium`,
  refc, u/v/gh on isobaricInhPa. HRRR rows already run south to north.
- HRRR winds are grid-relative. Everything is computed in grid space and drawn in
  HRRR's own LambertConformal (lon0 -97.5, lat1=lat2=38.5, sphere 6371229), so arrows
  need no rotation.
- Herbie search strings need the trailing colon (`:HGT:surface:`) to avoid partial matches.

## Tuning history

- Smoothing 15 km found ~49,000 km of "boundaries" (outflows, terrain noise) and
  convergence median 13e-5 s-1 (study: ~4-15). 35 km + CONV_MIN 3e-5 + 150 km minimum
  gave ~14,000 km and medians 5-9, closer to the study's analysis scale.

## Calibration log

- **2026-04-29 West TX (Ozona).** Dryline N-S, westerly 2-8 km shear across it:
  orange (discrete), M median ~3. Reality: isolated long-lived supercell. Agrees.
- **2026-06-11 northern Illinois.** SW-NE front with SW flow aloft along it: mostly
  blue (lines), normal shear ~3 m/s. Reality: discrete cells in N Illinois that
  likely formed ahead of the front (warm sector, outside the method). Inconclusive.
- **Still needed:** a day Daan knows went linear along a cold front, to check the blue end.

## Open ideas

- Boundary-relative mean wind (track boundary motion between hours), per the 2010 paper.
- Boundary type (front vs dryline vs trough) from theta/dewpoint contrast across it.
- Run on a schedule once calibrated.
