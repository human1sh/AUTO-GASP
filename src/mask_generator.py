"""SExtractor execution and WCS-aligned target galaxy masking."""

from __future__ import annotations

import math
import os
import shutil
import subprocess

import matplotlib.pyplot as plt
from astropy.coordinates import Angle, SkyCoord
from astropy.io import fits
from astropy.table import Table
from astropy.visualization import ZScaleInterval
from astropy.wcs import WCS
from astropy.wcs.utils import skycoord_to_pixel
from photutils.aperture import EllipticalAperture


def find_sextractor_binary() -> str:
    """Resolve the SExtractor executable from env var or PATH."""
    env_bin = os.environ.get("SEXTRACTOR_BIN")
    if env_bin and os.path.isfile(env_bin):
        return env_bin
    for candidate in ("source-extractor", "sex"):
        resolved = shutil.which(candidate)
        if resolved:
            return resolved
    raise FileNotFoundError(
        "Could not find SExtractor executable ('source-extractor' or 'sex') in PATH or SEXTRACTOR_BIN."
    )


def generate_sextractor_mask(ra, dec, work_dir, fold_name):
    """Run SExtractor, mask the target galaxy from the segmentation map, and save 3-panel diagnostics."""
    sex_bin = find_sextractor_binary()
    subprocess.run(
        [sex_bin, "I_image.fits", "I_image.fits", "-c", "default.sex"],
        cwd=work_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=True,
    )
    cat_file = os.path.join(work_dir, "sources.cat")
    tab = Table.read(cat_file, format="ascii.sextractor", names=["XW", "YW", "XI", "YI", "FK", "KR", "AI", "BI", "TI"])
    if len(tab) == 0:
        raise ValueError(f"SExtractor detected 0 sources in '{work_dir}/I_image.fits'")

    seg_file = os.path.join(work_dir, "S1.SEG.fits")
    aper_file = os.path.join(work_dir, "S3.APER.fits")
    target_coord = SkyCoord(ra, dec, frame="icrs", unit="deg")
    with fits.open(seg_file) as hdul:
        seg_hdr = hdul[0].header
        seg_data = hdul[0].data.copy()
        cx, cy = skycoord_to_pixel(target_coord, wcs=WCS(seg_hdr))
        dist = [(row, math.hypot(cx - row["XI"], cy - row["YI"])) for row in tab]
        reg, _ = min(dist, key=lambda item: item[1])
        apr = EllipticalAperture(
            (reg["XI"], reg["YI"]),
            reg["KR"] * reg["AI"],
            reg["KR"] * reg["BI"],
            Angle(reg["TI"], "deg"),
        )
        ny, nx = seg_data.shape
        iy = min(max(int(round(reg["YI"])), 0), ny - 1)
        ix = min(max(int(round(reg["XI"])), 0), nx - 1)
        idd = seg_data[iy, ix]
        if idd > 0:
            seg_data[seg_data == idd] = 0
        segm_file = os.path.join(work_dir, "S2.SEGM.fits")
        fits.PrimaryHDU(seg_data).writeto(segm_file, overwrite=True)
        reg_tab = Table(rows=[reg], names=["XW", "YW", "XI", "YI", "FK", "KR", "AI", "BI", "TI"])
        reg_tab.write(os.path.join(work_dir, "gal-prop.fits"), overwrite=True)

    # Plot Segmentation Diagnostics
    with fits.open(seg_file) as seg_hdul, fits.open(aper_file) as apr_hdul, fits.open(segm_file) as segm_hdul:
        images = [seg_hdul[0].data, apr_hdul[0].data, segm_hdul[0].data]
        titles = ["SEG Image", "APER Image", "SEGM Image"]
        fig, ax = plt.subplots(1, 3, figsize=(17, 5))
        for i, (img, tit) in enumerate(zip(images, titles)):
            d1, d2 = ZScaleInterval().get_limits(img)
            im = ax[i].imshow(img, cmap="gray", origin="lower", vmin=d1, vmax=d2)
            if i == 0:
                apr.plot(color="green", lw=2.0, ax=ax[i])
            ax[i].set_title(tit)
            ax[i].set_xlabel("X-axis [pix]")
            ax[i].set_ylabel("Y-axis [pix]")
            fig.colorbar(im, ax=ax[i], shrink=0.8)
        fig.tight_layout()
        fig.suptitle(f"Segmentation image - {fold_name}", y=1.05)
        fig.savefig(os.path.join(work_dir, "1.SExtractor-segmentation.png"), format="png", bbox_inches="tight")
        plt.close(fig)

    print("[1/3] SExtractor Segmentation Mask : Generated")
