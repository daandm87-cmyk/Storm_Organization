# Storm Organization: discrete or lines?

HRRR maps of the boundaries storms are likely to form on (fronts, drylines,
troughs), each coloured by whether storms that form there tend to **stay
discrete** or **organize into lines** within the first ~3 hours.

Live pages: https://daandm87-cmyk.github.io/Storm_Organization/

## The science

SPC's Dial & Racy studied storms initiating on synoptic boundaries
(22nd Conf. Severe Local Storms, 2004; expanded as Dial, Racy & Thompson
2010, *Wea. Forecasting* 25, 1430-1446). Three kinematic quantities
separated the outcomes best, combined into one **mode parameter**:

```
M = (A/25 x S/13) / (C/9)
```

| | meaning | lines (25th-75th pct) | discrete (25th-75th pct) |
|---|---|---|---|
| A | angle between the 2-6 km mean wind and the boundary (deg) | 5-17 | 32-47 |
| S | 2-6 km shear component normal to the boundary (m/s) | 4-12 | 14-26 |
| C | low-level convergence on the boundary (1e-5 s-1) | stronger | weaker |
| M | mode parameter | 75th pct 0.83 | 25th pct 1.80 |

The 2-8 km layer replaces 2-6 km when storm tops exceed 9 km AGL. Cold
fronts leaned toward lines; drylines and pre-frontal troughs leaned
discrete. The 2010 paper adds that the main driver is how long storms stay
in the boundary's lifting zone, and that the wind relative to the moving
boundary discriminates better than the ground-relative wind.

Map classes: **lines likely** M < 1, **mixed** 1-1.8, **discrete likely**
M >= 1.8. Colours are Okabe-Ito blue / reddish purple / orange (safe for
red-green colour blindness).

## How it is computed (`storm_org.py`)

1. Download only the needed HRRR fields (~30 MB per hour via Herbie byte
   ranges): 10 m wind, MLCAPE/CIN (90-0 mb), equilibrium level, terrain,
   land mask, composite reflectivity, and u/v/height on 14 pressure levels.
2. Smooth the 10 m wind (35 km) and compute convergence. Boundaries are the
   ridge lines of convergence (Hessian method), at least 3e-5 s-1 and 150 km long.
3. For each boundary point, sample the environment 30 km to the unstable
   (higher-CAPE) side.
4. Interpolate the wind profile to heights AGL, get the 2-6/2-8 km mean wind
   and shear, take angle and normal component, and compute M.
5. Give a verdict only under the study's conditions: MLCAPE >= 250 J/kg,
   MLCIN >= -150 J/kg and 0-6 km shear >= 30 kt. Other boundaries are drawn grey.

All of this runs in HRRR's own grid with grid-relative winds, and the map uses
the same Lambert projection, so no wind rotation is needed.

## Running it

GitHub: Actions > *Generate storm organization maps* > Run workflow, or the
Run button in the Command Center. Leave the input blank for the latest run,
or enter a past run (`2026-04-29T12`) to replay a day.

Locally:

```
pip install -r requirements.txt
python make_maps.py                                  # latest run, 18Z-03Z, all regions
python make_maps.py --run 2026-04-29T12 --hours 20,21,22 --regions index,texas
```

Pages are written to `docs/` (served by GitHub Pages from `/docs`).

## Limits

- 37 cases in the original study; treat it as one input, not a verdict.
- Only storms forming **on** a boundary; warm-sector storms are outside its scope.
- Boundaries are what HRRR shows; outflow boundaries from earlier storms depend on HRRR's convection.
- Uses the ground-relative mean wind (as in the formula); boundary motion is not yet tracked.
- HRRR's 3 km convergence is sharper than the study's analysis; heavy smoothing
  and clipping C to the study's 2-20 range keep it comparable. Calibrate on real days.
