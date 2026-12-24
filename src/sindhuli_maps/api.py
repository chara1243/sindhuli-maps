"""Public interface. Author: Charan Bhattarai."""
import importlib
import os
from pathlib import Path


def run(project, asset_root=None, out="output", what=("location", "themes", "table")):
    """Make the maps.

    project    : your Google Earth Engine project ID
    asset_root : folder holding the boundary assets (default: projects/<project>/assets)
    out        : output folder
    what       : any of "location", "themes", "table"
    Authenticate once beforehand with `earthengine authenticate`.
    """
    import ee
    ee.Initialize(project=project)
    os.environ["SINDHULI_ASSET_ROOT"] = asset_root or f"projects/{project}/assets"
    out = Path(out).resolve()
    for sub in ("maps", "theme_maps"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    old = os.getcwd()
    os.chdir(out)
    try:
        m = importlib.import_module("sindhuli_maps._engine")
        names = list(m.UNITS)
        if "location" in what:
            m.make_map(names, "Location Map of the Study Area", "00_study_area_all")
            for i, n in enumerate(names, 1):
                m.make_map([n], f"Location Map: {n}", f"{i:02d}_{n.replace(' ', '_')}")
        if "themes" in what:
            for key in m.THEMES:
                m.theme_map(key, names, f"{key}_00_all")
                for i, n in enumerate(names, 1):
                    m.theme_map(key, [n], f"{key}_{i:02d}_{n.replace(' ', '_')}")
        if "table" in what:
            m.area_table().to_csv("theme_maps/area_by_class.csv", index=False)
    finally:
        os.chdir(old)
    return out
