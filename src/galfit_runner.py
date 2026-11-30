"""GALFIT 1-component Sersic runner and feedme template updater."""

from __future__ import annotations

import os
import re
import shutil
import subprocess

import numpy as np
from astropy.table import Table


def resolve_galfit_env() -> tuple[str, dict[str, str]]:
    """Resolve the `galfit` binary and construct an environment with CFITSIO library paths."""
    env = os.environ.copy()
    galfit_dir = os.environ.get("GALFIT_DIR")
    cfitsio_dir = os.environ.get("CFITSIO_DIR")

    if galfit_dir:
        env["PATH"] = f"{galfit_dir}:{env.get('PATH', '')}"
    if cfitsio_dir:
        env["LD_LIBRARY_PATH"] = f"{cfitsio_dir}:{env.get('LD_LIBRARY_PATH', '')}"

    galfit_bin = shutil.which("galfit", path=env.get("PATH"))
    if galfit_bin is None:
        default_dir = os.path.expanduser("~/galfit3.0.7d")
        default_cfitsio = os.path.join(default_dir, "cfitsio")
        candidate = os.path.join(default_dir, "galfit")
        if os.path.isfile(candidate):
            env["PATH"] = f"{default_dir}:{env.get('PATH', '')}"
            if os.path.isdir(default_cfitsio):
                env["LD_LIBRARY_PATH"] = f"{default_cfitsio}:{env.get('LD_LIBRARY_PATH', '')}"
            galfit_bin = candidate

    if galfit_bin is None:
        raise FileNotFoundError(
            "Could not find 'galfit' executable. Add it to PATH or set GALFIT_DIR / CFITSIO_DIR."
        )
    return galfit_bin, env


def update_galfit_feedme(
    feedme_path: str,
    x: float,
    y: float,
    axis_ratio: float,
    pa: float,
    pixel_scale: float | None = None,
) -> None:
    """Update Object 1 Sersic parameters (and optional plate scale) in a `galfit.feedme` file."""
    with open(feedme_path, "r", encoding="utf-8") as file:
        lines = file.readlines()

    in_primary_object = False
    updated_lines: list[str] = []
    for line in lines:
        stripped = line.lstrip()
        if pixel_scale is not None and re.match(r"^K\)", stripped):
            updated_lines.append(f"K) {pixel_scale:.4f} {pixel_scale:.4f}        # Plate scale (dx dy)    [arcsec per pixel]\n")
            continue

        if re.match(r"^#\s*Object number:\s*1\b", stripped):
            in_primary_object = True
        elif re.match(r"^#\s*Object number:\s*[2-9]\d*\b", stripped):
            in_primary_object = False
        elif in_primary_object and re.match(r"^0\)\s*sky\b", stripped):
            in_primary_object = False

        if in_primary_object:
            if re.match(r"^1\)", stripped):
                updated_lines.append(f" 1) {x}  {y} 1 1  # position x, y\n")
                continue
            if re.match(r"^9\)", stripped):
                updated_lines.append(f" 9) {np.round(axis_ratio, 4)}      1          # axis ratio (b/a)\n")
                continue
            if re.match(r"^10\)", stripped):
                updated_lines.append(f" 10) {pa}       1          # position angle (PA) [deg: Up=0, Left=90]\n")
                continue

        updated_lines.append(line)

    with open(feedme_path, "w", encoding="utf-8") as file:
        file.writelines(updated_lines)


def run_galfit_single_sersic(work_dir: str, pixel_scale: float | None = None) -> str:
    """Execute single 1-Component Sersic GALFIT fit."""
    for f in os.listdir(work_dir):
        if f.endswith(".log") or f.endswith("block.fits"):
            os.remove(os.path.join(work_dir, f))

    i_file = "galfit.feedme"
    o_file = "galfit.01"
    prop_file = os.path.join(work_dir, "gal-prop.fits")
    t = Table.read(prop_file)

    input_path = os.path.join(work_dir, i_file)
    output_path = os.path.join(work_dir, o_file)
    update_galfit_feedme(
        input_path,
        x=float(t["XI"][0]),
        y=float(t["YI"][0]),
        axis_ratio=float(t["BI"][0] / t["AI"][0]),
        pa=float(t["TI"][0]),
        pixel_scale=pixel_scale,
    )

    galfit_bin, env = resolve_galfit_env()
    subprocess.run([galfit_bin, i_file], cwd=work_dir, env=env, capture_output=True, text=True, check=True)
    subprocess.run([galfit_bin, "-o3", o_file], cwd=work_dir, env=env, capture_output=True, text=True, check=True)
    if os.path.isfile(output_path):
        print("[2/3] GALFIT 1C Fit : Successful")
        return "DONE"
    print("[2/3] GALFIT 1C Fit : Unsuccessful")
    return "NOT DONE"
