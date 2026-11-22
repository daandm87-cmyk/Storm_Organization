"""Storm organization along boundaries: will storms stay discrete or form lines?

Implements the SPC "mode parameter" of Dial & Racy (22nd Conf. Severe Local
Storms, 2004; expanded as Dial, Racy & Thompson 2010, Wea. Forecasting 25,
1430-1446) on HRRR data:

    M = (A/25 x S/13) / (C/9)

    A = angle (deg) between the 2-6 km (or 2-8 km) mean wind and the boundary
    S = component (m/s) of the 2-6 km (or 2-8 km) shear normal to the boundary
    C = low-level convergence on the boundary (x 1e-5 s-1)
    The 2-8 km layer is used when storm tops exceed 9 km AGL, else 2-6 km.

In their 37 cases (fall 2003 - summer 2004) storms that became lines within
3 h had M mostly below 1 (75th percentile 0.83); storms that stayed discrete
had M mostly above ~1.8 (25th percentile 1.80). Only cases with surface-based
storms, a synoptic boundary and 0-6 km shear >= 30 kt were included, so the
map only gives a verdict under those conditions.

Everything is computed in HRRR's own grid (grid-relative winds, 3 km spacing),
so no wind rotation is needed; the map is drawn in the same Lambert projection.
"""
from __future__ import annotations

import datetime
import sys
import warnings
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8")  # Herbie prints emoji; Windows cp1252 crashes
    except Exception:
        pass
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)


# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------
GRID_KM = 3.0                 # HRRR grid spacing

# Boundary detection (ridges of low-level convergence)
WIND_SMOOTH_KM = 35.0         # Gaussian sigma on 10 m winds before convergence. Large on
                              # purpose: keeps synoptic boundaries (fronts, drylines, troughs)
                              # and smooths away storm outflows; also brings HRRR convergence
                              # down to the analysis scale the study used
CONV_MIN = 3.0e-5             # s-1, weakest convergence that counts as a boundary
MIN_BOUNDARY_KM = 150.0       # drop boundary pieces shorter than this
MAX_TERRAIN_M = 2000.0        # ignore mountain convergence (study: east of the Rockies)
EDGE_PX = 12                  # ignore the outer rim of the HRRR domain

# Environment sampling: storms ingest the air on the warm/unstable side
ENV_OFFSET_KM = 30.0

# Study conditions (outside these the map shows the boundary but no verdict)
MLCAPE_MIN = 250.0            # J/kg, surface-based storms possible
MLCIN_MIN = -150.0            # J/kg, more negative = capped
SHEAR06_MIN_KT = 30.0         # study inclusion criterion

# Layers (paper: 2-6 km, or 2-8 km when storm tops > 9 km AGL)
LAYER_BOTTOM_M = 2000.0
LAYER_TOP_LOW_M = 6000.0
LAYER_TOP_HIGH_M = 8000.0
TALL_STORM_TOP_M = 9000.0

# Mode parameter normalisation (Dial & Racy) and class limits
A_NORM, S_NORM, C_NORM = 25.0, 13.0, 9.0
C_CLIP = (2.0, 20.0)          # range of convergence seen in the study (x1e-5 s-1);
                              # HRRR's 3 km convergence is sharper than their analysis
M_LINES_BELOW = 1.0           # M < 1     -> lines likely
M_DISCRETE_ABOVE = 1.8        # M >= 1.8  -> discrete likely; between = mixed

PRS_LEVELS = [900, 850, 800, 750, 700, 650, 600, 550, 500, 450, 400, 350, 300, 250]

SFC_SEARCH = (r":(?:UGRD|VGRD):10 m above ground:|:HGT:surface:|:LAND:surface:"
              r"|:CAPE:90-0 mb above ground:|:CIN:90-0 mb above ground:"
              r"|:HGT:equilibrium level:|:REFC:entire atmosphere")
PRS_SEARCH = r":(?:UGRD|VGRD|HGT):(?:" + "|".join(str(p) for p in PRS_LEVELS) + r") mb:"


# ---------------------------------------------------------------------------
# Data loading (only the GRIB messages we need, via Herbie byte ranges)
# ---------------------------------------------------------------------------
def _herbie(run_time, product, fxx, save_dir):
    from herbie import Herbie
    return Herbie(date=run_time, model="hrrr", product=product, fxx=fxx,
                  save_dir=save_dir, verbose=False)


def _as_list(ds):
    return ds if isinstance(ds, list) else [ds]


def _pick(dsets, name, level_type=None, level_value=None):
    """Find a DataArray by cfgrib short name and GRIB typeOfLevel."""
    for ds in dsets:
        if name not in ds.data_vars:
            continue
        da = ds[name]
        if level_type and da.attrs.get("GRIB_typeOfLevel") != level_type:
            continue
        if level_value is not None:
            lvl = da.attrs.get("GRIB_typeOfLevel")
            if lvl in da.coords and float(np.atleast_1d(da[lvl].values)[0]) != level_value:
                continue
        return da
    found = [(n, ds[n].attrs.get("GRIB_typeOfLevel")) for ds in dsets for n in ds.data_vars]
    raise RuntimeError(f"HRRR field {name}/{level_type} not found; have {found}")


@dataclass
class Fields:
    lat: np.ndarray
    lon: np.ndarray
    u10: np.ndarray
    v10: np.ndarray
    orog: np.ndarray
    land: np.ndarray
    mlcape: np.ndarray
    mlcin: np.ndarray
    el: np.ndarray            # equilibrium level height, m MSL (NaN where none)
    refc: np.ndarray
    gh: np.ndarray            # [level, y, x] geopotential height, m MSL
    u: np.ndarray             # [level, y, x] grid-relative
    v: np.ndarray
    valid_time: datetime.datetime


def load_fields(run_time, fxx, save_dir="./hrrr_data") -> Fields:
    sfc = _as_list(_herbie(run_time, "sfc", fxx, save_dir).xarray(SFC_SEARCH, remove_grib=False))
    prs = _as_list(_herbie(run_time, "prs", fxx, save_dir).xarray(PRS_SEARCH, remove_grib=False))

    u10 = _pick(sfc, "u10")
    lat = u10.latitude.values
    lon = ((u10.longitude.values + 180.0) % 360.0) - 180.0
    vt = u10.valid_time.values if "valid_time" in u10.coords else None

    pu = _pick(prs, "u", "isobaricInhPa").sortby("isobaricInhPa", ascending=False)
    pv = _pick(prs, "v", "isobaricInhPa").sortby("isobaricInhPa", ascending=False)
    pgh = _pick(prs, "gh", "isobaricInhPa").sortby("isobaricInhPa", ascending=False)

    el = _pick(sfc, "gh", "equilibrium").values.astype(np.float32)
    f = Fields(
        lat=lat, lon=lon,
        u10=u10.values, v10=_pick(sfc, "v10").values,
        orog=_pick(sfc, "orog").values,
        land=_pick(sfc, "lsm").values,
        mlcape=_pick(sfc, "cape", "pressureFromGroundLayer").values,
        mlcin=_pick(sfc, "cin", "pressureFromGroundLayer").values,
        el=el, refc=_pick(sfc, "refc").values,
        gh=pgh.values, u=pu.values, v=pv.values,
        valid_time=(datetime.datetime.fromtimestamp(int(vt.astype("datetime64[s]").astype(int)),
                                                    datetime.timezone.utc).replace(tzinfo=None)
                    if vt is not None else run_time + datetime.timedelta(hours=fxx)),
    )
    # Make sure row index increases northward so axis 0 is the grid's +y.
    mid = lat.shape[1] // 2
    if lat[0, mid] > lat[-1, mid]:
        for name in ("lat", "lon", "u10", "v10", "orog", "land", "mlcape", "mlcin", "el", "refc"):
            setattr(f, name, getattr(f, name)[::-1, :])
        for name in ("gh", "u", "v"):
            setattr(f, name, getattr(f, name)[:, ::-1, :])
    return f


# ---------------------------------------------------------------------------
# Physics
# ---------------------------------------------------------------------------
def _smooth(a, sigma_km):
    return ndimage.gaussian_filter(a, sigma_km / GRID_KM, mode="nearest")


def _sample(field, rows, cols):
    """Bilinear sample of a 2-D field at fractional (row, col) points."""
    return ndimage.map_coordinates(field, [rows, cols], order=1, mode="nearest")


def _interp_height(z, f, zt):
    """Linear interpolation of profiles f[N, L] (heights z[N, L], ascending) to zt[N]."""
    n_lev = z.shape[1]
    idx = np.clip((z < zt[:, None]).sum(axis=1) - 1, 0, n_lev - 2)
    rows = np.arange(z.shape[0])
    z0, z1 = z[rows, idx], z[rows, idx + 1]
    w = np.clip((zt - z0) / np.maximum(z1 - z0, 1e-3), 0.0, 1.0)
    return f[rows, idx] + w * (f[rows, idx + 1] - f[rows, idx])


@dataclass
class HourResult:
    valid_time: datetime.datetime
    lat: np.ndarray            # boundary points
    lon: np.ndarray
    relevant: np.ndarray       # bool: study conditions met
    m: np.ndarray              # mode parameter
    angle: np.ndarray          # deg between layer mean wind and boundary
    shear_n: np.ndarray        # m/s layer shear normal to boundary
    conv: np.ndarray           # x1e-5 s-1 (unclipped)
    shear_u: np.ndarray        # layer shear vector (grid-relative), for arrows
    shear_v: np.ndarray
    rows: np.ndarray
    cols: np.ndarray
    layer_top_km: np.ndarray
    bg_lat: np.ndarray         # background fields, every 2nd grid point
    bg_lon: np.ndarray
    bg_mlcape: np.ndarray
    bg_refc: np.ndarray
    diagnostics: dict


def compute_hour(run_time, fxx, save_dir="./hrrr_data") -> HourResult:
    f = load_fields(run_time, fxx, save_dir)
    dx = GRID_KM * 1000.0
    ny, nx = f.u10.shape

    # 1. Low-level convergence from smoothed 10 m winds
    us, vs = _smooth(f.u10, WIND_SMOOTH_KM), _smooth(f.v10, WIND_SMOOTH_KM)
    conv = -(np.gradient(us, dx, axis=1) + np.gradient(vs, dx, axis=0))

    # 2. Ridge lines of convergence: the boundary normal is the direction of
    #    strongest curvature (Hessian eigenvector), and a ridge point is a
    #    local maximum along that normal.
    cy, cx = np.gradient(conv, dx)
    hyy, hyx = np.gradient(cy, dx)
    hxy, hxx = np.gradient(cx, dx)
    hxy = 0.5 * (hxy + hyx)
    tr2 = 0.5 * (hxx + hyy)
    disc = np.sqrt((0.5 * (hxx - hyy)) ** 2 + hxy ** 2)
    lam1 = tr2 - disc                                   # most negative curvature
    va = np.stack([hxy, lam1 - hxx])                    # two eigenvector forms; pick
    vb = np.stack([lam1 - hyy, hxy])                    # the better-conditioned one
    use_a = np.hypot(*va) >= np.hypot(*vb)
    nxv = np.where(use_a, va[0], vb[0])
    nyv = np.where(use_a, va[1], vb[1])
    norm = np.hypot(nxv, nyv)
    norm[norm == 0] = 1.0
    nxv, nyv = nxv / norm, nyv / norm

    rr, cc = np.mgrid[0:ny, 0:nx]
    ahead = _sample(conv, rr + nyv, cc + nxv)
    behind = _sample(conv, rr - nyv, cc - nxv)
    ridge = (conv >= ahead) & (conv >= behind) & (conv > CONV_MIN) & (lam1 < 0)
    ridge &= (f.orog < MAX_TERRAIN_M) & (f.land > 0.5)
    ridge[:EDGE_PX, :] = ridge[-EDGE_PX:, :] = False
    ridge[:, :EDGE_PX] = ridge[:, -EDGE_PX:] = False

    labels, n_lab = ndimage.label(ridge, structure=np.ones((3, 3)))
    if n_lab:
        sizes = ndimage.sum(ridge, labels, index=np.arange(1, n_lab + 1))
        keep = np.zeros(n_lab + 1, bool)
        keep[1:] = sizes * GRID_KM >= MIN_BOUNDARY_KM
        ridge = keep[labels]
    rows, cols = np.nonzero(ridge)
    bnx, bny = nxv[rows, cols], nyv[rows, cols]

    # 3. Environment on the unstable side of each boundary point
    off = ENV_OFFSET_KM / GRID_KM
    cape_plus = _sample(f.mlcape, rows + bny * off, cols + bnx * off)
    cape_minus = _sample(f.mlcape, rows - bny * off, cols - bnx * off)
    sgn = np.where(cape_plus >= cape_minus, 1.0, -1.0)
    er = np.clip(np.rint(rows + sgn * bny * off).astype(int), 0, ny - 1)
    ec = np.clip(np.rint(cols + sgn * bnx * off).astype(int), 0, nx - 1)

    mlcape = f.mlcape[er, ec]
    mlcin = f.mlcin[er, ec]
    orog = f.orog[er, ec]
    el_agl = f.el[er, ec] - orog

    # Wind profiles: 10 m first, then pressure levels above ground
    zlev = f.gh[:, er, ec].T - orog[:, None]            # [N, L] m AGL
    ulev, vlev = f.u[:, er, ec].T, f.v[:, er, ec].T
    u10p, v10p = f.u10[er, ec], f.v10[er, ec]
    below = zlev <= 10.0
    zlev = np.where(below, 10.0 + 1e-3 * np.arange(zlev.shape[1])[None, :], zlev)
    ulev = np.where(below, u10p[:, None], ulev)
    vlev = np.where(below, v10p[:, None], vlev)
    z = np.concatenate([np.full((len(rows), 1), 10.0), zlev], axis=1)
    up = np.concatenate([u10p[:, None], ulev], axis=1)
    vp = np.concatenate([v10p[:, None], vlev], axis=1)

    top = np.where(np.nan_to_num(el_agl, nan=0.0) > TALL_STORM_TOP_M, LAYER_TOP_HIGH_M, LAYER_TOP_LOW_M)
    bottom = np.full(len(rows), LAYER_BOTTOM_M)
    ub, vb_ = _interp_height(z, up, bottom), _interp_height(z, vp, bottom)
    ut, vt = _interp_height(z, up, top), _interp_height(z, vp, top)
    samples = np.linspace(0.0, 1.0, 25)
    um = np.mean([_interp_height(z, up, bottom + s * (top - bottom)) for s in samples], axis=0)
    vm = np.mean([_interp_height(z, vp, bottom + s * (top - bottom)) for s in samples], axis=0)
    u6, v6 = _interp_height(z, up, np.full(len(rows), 6000.0)), _interp_height(z, vp, np.full(len(rows), 6000.0))
    shear06_kt = np.hypot(u6 - u10p, v6 - v10p) * 1.943844

    # 4. Mode parameter
    tx, ty = -bny, bnx                                  # boundary tangent
    speed = np.maximum(np.hypot(um, vm), 1e-6)
    angle = np.degrees(np.arccos(np.clip(np.abs(um * tx + vm * ty) / speed, 0.0, 1.0)))
    su, sv = ut - ub, vt - vb_
    shear_n = np.abs(su * bnx + sv * bny)
    conv_pt = conv[rows, cols] * 1e5
    m = (angle / A_NORM) * (shear_n / S_NORM) / (np.clip(conv_pt, *C_CLIP) / C_NORM)

    relevant = (mlcape >= MLCAPE_MIN) & (mlcin >= MLCIN_MIN) & (shear06_kt >= SHEAR06_MIN_KT)

    # Diagnostics (boundary length in km per class, relevant points only)
    mr = m[relevant]
    km = lambda mask: int(mask.sum() * GRID_KM)
    diag = {
        "boundary_km": km(np.ones_like(m, bool)),
        "relevant_km": km(relevant),
        "lines_km": km(mr < M_LINES_BELOW),
        "mixed_km": km((mr >= M_LINES_BELOW) & (mr < M_DISCRETE_ABOVE)),
        "discrete_km": km(mr >= M_DISCRETE_ABOVE),
        "m_median": float(np.median(mr)) if mr.size else float("nan"),
        "angle_median": float(np.median(angle[relevant])) if mr.size else float("nan"),
        "shear_n_median": float(np.median(shear_n[relevant])) if mr.size else float("nan"),
        "conv_median": float(np.median(conv_pt[relevant])) if mr.size else float("nan"),
        "tall_layer_pct": float(100 * np.mean(top[relevant] == LAYER_TOP_HIGH_M)) if mr.size else float("nan"),
        "mlcape_max": float(np.nanmax(f.mlcape)),
        "refc_max": float(np.nanmax(f.refc)),
    }

    return HourResult(
        valid_time=f.valid_time, lat=f.lat[rows, cols], lon=f.lon[rows, cols],
        relevant=relevant, m=m, angle=angle, shear_n=shear_n, conv=conv_pt,
        shear_u=su, shear_v=sv, rows=rows, cols=cols, layer_top_km=top / 1000.0,
        bg_lat=f.lat[::2, ::2], bg_lon=f.lon[::2, ::2],
        bg_mlcape=f.mlcape[::2, ::2],
        bg_refc=ndimage.gaussian_filter(f.refc, 1.0)[::2, ::2],
        diagnostics=diag,
    )
