"""Map rendering for storm_org.HourResult (one PNG per hour and extent)."""
from __future__ import annotations

import io

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
import cartopy.crs as ccrs
import cartopy.feature as cfeature

from storm_org import M_DISCRETE_ABOVE, M_LINES_BELOW

# HRRR's own projection: grid-relative wind vectors are correct in it as-is.
HRRR_CRS = ccrs.LambertConformal(
    central_longitude=-97.5, central_latitude=38.5, standard_parallels=(38.5, 38.5),
    globe=ccrs.Globe(ellipse="sphere", semimajor_axis=6371229, semiminor_axis=6371229))
PC = ccrs.PlateCarree()

# Okabe-Ito colours: chosen to stay distinct for red-green colour blindness.
COL_LINES = "#0072B2"      # blue
COL_MIXED = "#CC79A7"      # reddish purple
COL_DISCRETE = "#E69F00"   # orange
COL_NO_VERDICT = "#8f8f8f"
MODE_CMAP = ListedColormap([COL_LINES, COL_MIXED, COL_DISCRETE])
MODE_NORM = BoundaryNorm([0, M_LINES_BELOW, M_DISCRETE_ABOVE, 1e9], MODE_CMAP.N)
CAPE_LEVELS = [250, 1000, 2000, 3000, 6000]
CAPE_COLORS = ["#e9e9e9", "#dadada", "#c9c9c9", "#b6b6b6"]
ARROW_SPACING_PX = 22      # ~66 km between shear arrows along boundaries


def _thin(rows, cols, spacing):
    """Keep one point per spacing x spacing block of grid cells."""
    if rows.size == 0:
        return np.zeros(0, int)
    block = (rows // spacing) * 100000 + (cols // spacing)
    _, first = np.unique(block, return_index=True)
    return first


MAP_HEIGHT_IN = 7.4
TOP_IN, BOTTOM_IN = 0.75, 0.55


def render_hour(res, run_time, fxx, extent, label=None):
    # Size the figure to the map's own shape so it fills the image.
    probe = plt.figure()
    pax = probe.add_axes([0, 0, 1, 1], projection=HRRR_CRS)
    pax.set_extent(extent, crs=PC)
    x0, x1, y0, y1 = pax.get_extent()
    plt.close(probe)
    width = max(9.0, MAP_HEIGHT_IN * (x1 - x0) / (y1 - y0) + 0.3)
    height = MAP_HEIGHT_IN + TOP_IN + BOTTOM_IN
    fig = plt.figure(figsize=(width, height))
    ax = fig.add_axes([0.15 / width, BOTTOM_IN / height, 1 - 0.3 / width, MAP_HEIGHT_IN / height],
                      projection=HRRR_CRS)
    ax.set_extent(extent, crs=PC)
    ax.add_feature(cfeature.LAND.with_scale("50m"), facecolor="#f7f7f5", zorder=0)
    ax.add_feature(cfeature.OCEAN.with_scale("50m"), facecolor="#d9e6ef", zorder=0)
    ax.add_feature(cfeature.LAKES.with_scale("50m"), facecolor="#d9e6ef", edgecolor="#9fb3c2", lw=0.3, zorder=1)
    ax.add_feature(cfeature.STATES.with_scale("50m"), edgecolor="#7a7a7a", lw=0.45, zorder=2)
    ax.add_feature(cfeature.BORDERS.with_scale("50m"), edgecolor="#555", lw=0.6, zorder=2)
    ax.add_feature(cfeature.COASTLINE.with_scale("50m"), edgecolor="#555", lw=0.5, zorder=2)

    # Background: MLCAPE (grey shades) and where HRRR has storms (30 dBZ)
    ax.contourf(res.bg_lon, res.bg_lat, res.bg_mlcape, levels=CAPE_LEVELS,
                colors=CAPE_COLORS, transform=PC, zorder=1, extend="max")
    if np.nanmax(res.bg_refc) >= 30:
        ax.contour(res.bg_lon, res.bg_lat, res.bg_refc, levels=[30], colors="black",
                   linewidths=0.6, transform=PC, zorder=3)

    rel = res.relevant
    # Boundaries outside the study conditions: thin grey, no verdict
    ax.scatter(res.lon[~rel], res.lat[~rel], s=0.8, c=COL_NO_VERDICT, linewidths=0,
               transform=PC, zorder=4)
    # Boundaries with a verdict, coloured by mode parameter class
    ax.scatter(res.lon[rel], res.lat[rel], s=7, c=res.m[rel], cmap=MODE_CMAP, norm=MODE_NORM,
               linewidths=0, transform=PC, zorder=5)

    # Shear arrows (2-6 / 2-8 km layer shear) along boundaries with a verdict
    idx = np.nonzero(rel)[0]
    keep = idx[_thin(res.rows[idx], res.cols[idx], ARROW_SPACING_PX)]
    if keep.size:
        pts = HRRR_CRS.transform_points(PC, res.lon[keep], res.lat[keep])
        q = ax.quiver(pts[:, 0], pts[:, 1], res.shear_u[keep], res.shear_v[keep],
                      transform=HRRR_CRS, color="#1b1b1b", scale=600, width=0.0022,
                      headwidth=3.5, headlength=4, zorder=6)
        ax.quiverkey(q, 0.80, 0.5 * BOTTOM_IN / fig.get_figheight(), 20, "20 m/s 2-6/2-8 km shear",
                     labelpos="E", coordinates="figure", fontproperties={"size": 8.5})

    valid = res.valid_time
    title = label or f"{valid:%a %d %b %Y  %H:%M UTC}"
    h = fig.get_figheight()
    fig.text(0.012, 1 - 0.28 / h, f"Storm organization: discrete or lines?   {title}",
             fontsize=13, fontweight="bold", ha="left", va="center")
    fig.text(0.012, 1 - 0.58 / h, f"HRRR {run_time:%Y-%m-%d %H} UTC run, F{fxx:02d}.  "
             "Boundaries coloured by SPC mode parameter. Shading: MLCAPE 250/1000/2000/3000 J/kg.",
             fontsize=8.5, ha="left", va="center", color="#333")

    handles = [
        Line2D([], [], ls="", marker="o", ms=7, color=COL_LINES, label=f"Lines likely (M < {M_LINES_BELOW:g})"),
        Line2D([], [], ls="", marker="o", ms=7, color=COL_MIXED, label="Mixed"),
        Line2D([], [], ls="", marker="o", ms=7, color=COL_DISCRETE, label=f"Discrete likely (M ≥ {M_DISCRETE_ABOVE:g})"),
        Line2D([], [], ls="", marker="o", ms=4, color=COL_NO_VERDICT,
               label="Boundary, no verdict (MLCAPE<250, CIN<-150 or 0-6 km shear<30 kt)"),
        Line2D([], [], color="black", lw=0.8, label="HRRR 30 dBZ"),
    ]
    fig.legend(handles=handles, loc="center left", bbox_to_anchor=(0.005, 0.5 * BOTTOM_IN / h),
               ncol=3, fontsize=8, frameon=False, handletextpad=0.3, columnspacing=1.0)
    return fig


def render_to_png(res, run_time, fxx, extent, label=None, dpi=130) -> bytes:
    fig = render_hour(res, run_time, fxx, extent, label)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi)
    plt.close(fig)
    return buf.getvalue()
