"""Unit tests for AUTO-GASP configuration, feedme updating, and post-GALFIT parsing."""

from pathlib import Path
import shutil

import matplotlib
matplotlib.use("Agg")

import numpy as np
from astropy.io import fits
from astropy.table import Table

from src.config import prepare_work_directory
from src.galfit_runner import update_galfit_feedme
from src.post_galfit import get_param, process_galfit_1c_output


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_prepare_work_directory_and_feedme_mask_name(tmp_path: Path) -> None:
    config_dir = PROJECT_ROOT / "config"
    prepare_work_directory(str(tmp_path), str(config_dir))

    for fname in ("default.sex", "default.conv", "default.nnw", "Custom.param", "galfit.feedme", "gal.constraints"):
        assert (tmp_path / fname).is_file()

    feedme_text = (tmp_path / "galfit.feedme").read_text(encoding="utf-8")
    assert "F) S2.SEGM.fits" in feedme_text


def test_update_galfit_feedme_updates_object1_without_touching_sky(tmp_path: Path) -> None:
    feedme = tmp_path / "galfit.feedme"
    shutil.copy2(PROJECT_ROOT / "config" / "galfit.feedme", feedme)

    update_galfit_feedme(str(feedme), x=40.25, y=41.75, axis_ratio=0.81234, pa=45.5, pixel_scale=0.396)
    lines = feedme.read_text(encoding="utf-8").splitlines()

    assert any(l.strip().startswith("1) 40.25  41.75") for l in lines)
    assert any(l.strip().startswith("9) 0.8123") for l in lines)
    assert any(l.strip().startswith("10) 45.5") for l in lines)
    # Sky component (Object number: 2) must keep its sky background value untouched
    assert any(l.strip().startswith("1) 150.00") for l in lines)


def test_get_param_and_post_galfit_output(tmp_path: Path) -> None:
    hdr = fits.Header()
    hdr["1_MU_E"] = "*19.5000 +/- 0.0200*"
    hdr["1_RE"] = "[10.0000 +/- 0.1000]"
    hdr["1_N"] = "4.0000 +/- 0.0500"
    hdr["1_AR"] = "0.7500 +/- 0.0100"
    hdr["CHI2NU"] = 1.05

    assert np.isclose(get_param(hdr, "1_MU_E"), 19.5)
    assert np.isclose(get_param(hdr, "1_RE"), 10.0)

    img = np.ones((21, 21), dtype=np.float32)
    hdul = fits.HDUList(
        [
            fits.PrimaryHDU(),
            fits.ImageHDU(data=img * 2.0),
            fits.ImageHDU(data=img * 1.9, header=hdr),
            fits.ImageHDU(data=img * 0.1),
        ]
    )
    hdul.writeto(tmp_path / "imgblock.fits", overwrite=True)

    gal_tab = Table({"r_bulge_MR": [3.5], "n_bulge_MR": [3.8]})
    gal_tab.write(tmp_path / "gal-prop.fits", overwrite=True)

    process_galfit_1c_output(str(tmp_path), "RD=10.000,20.000", pixel_scale=0.396)
    assert (tmp_path / "2.Galfit-decomposition-1C.png").is_file()
    params_txt = (tmp_path / "galfit_params.txt").read_text(encoding="utf-8")
    assert "'1C'" in params_txt
    assert "3.96" in params_txt
