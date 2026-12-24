# sindhuli-maps

Publication maps for Sindhuli District, Bagmati Province, Nepal, made for climate and disaster risk resilient planning. Author: **Charan Bhattarai**.

[Project website](https://chara1243.github.io/sindhuli-maps/)

## What it makes
- Location maps for Kamalamai Municipality and Hariharpurgadhi, Marin and Ghyanglekh Rural Municipalities
- Land cover, landslide susceptibility and flood susceptibility maps (PNG and PDF)
- `area_by_class.csv`: hectares and percent of every class per local level

## Install
```bash
pip install git+https://github.com/chara1243/sindhuli-maps.git
```

## Use
```bash
earthengine authenticate
sindhuli-maps --project YOUR_EE_PROJECT --out output
```

## Required Earth Engine assets
Boundaries are not included. Upload these to your asset folder: `Kamalamai_Municipality_shp`, `Hariharpurgadhi_RM_shp`, `Marin_RM`, `Ghyanglekh_RM_shp`, `Sindhuli_district_shp`, `Bagmati_Province_shp`, `Nepal_shp_Municipalities`.

## Method
| Factor (landslide) | Weight | Scaling |
|---|---|---|
| Slope (SRTM) | 0.50 | slope / 45°, capped at 1 |
| Mean annual rainfall (CHIRPS 1991-2020) | 0.20 | (mm - 1000) / 1500, 0 to 1 |
| Land cover | 0.20 | trees 0.2 to bare 1.0 |
| Stream proximity (MERIT Hydro) | 0.10 | 1 - distance / 500 m, 0 to 1 |

Landslide classes: above 0.35 moderate, above 0.50 high, above 0.65 very high.

Flood: within 3 m above nearest drainage very high, 8 m high, 15 m moderate, otherwise low. Slopes over 15° are low.

## Limitations
These are unvalidated screening indices and do not replace field or engineering assessment.

## Data credits
SRTM (NASA/USGS), ESA WorldCover 2021 (CC BY 4.0), CHIRPS (UCSB Climate Hazards Center), MERIT Hydro (Yamazaki et al., 2019), USDOS LSIB, © OpenStreetMap contributors (ODbL).

## Cite
Bhattarai, C. (2026). sindhuli-maps (Version 0.1.0) [Computer software]. https://github.com/chara1243/sindhuli-maps
