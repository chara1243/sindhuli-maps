# Sindhuli mapping engine. Author: Charan Bhattarai. MIT License.
# Generated from Sindhuli_article_mapss.ipynb. Importing this loads Earth Engine data.
import os
import ee
# 1. DATA: your assets + neighbours + countries + named OSM features
import numpy as np, pandas as pd, geopandas as gpd, requests
from shapely.geometry import LineString, Point

ROOT = os.environ['SINDHULI_ASSET_ROOT'].rstrip('/') + '/'
UTM = 'EPSG:32645'
asset = lambda n: ee.FeatureCollection(ROOT + n)

def load(fc, tol=50):
    fc = fc.map(lambda f: f.setGeometry(f.geometry().simplify(tol)))
    g = ee.data.computeFeatures({'expression': fc, 'fileFormat': 'GEOPANDAS_GEODATAFRAME'})
    return g.set_crs('EPSG:4326', allow_override=True).to_crs(UTM)

UNITS = {   # name: (asset, outline colour, short label)
    'Kamalamai Municipality': ('Kamalamai_Municipality_shp', '#c0392b', 'Kamalamai'),
    'Hariharpurgadhi RM':     ('Hariharpurgadhi_RM_shp',     '#1f5f99', 'Hariharpurgadhi'),
    'Marin RM':               ('Marin_RM',                   '#6c3483', 'Marin'),
    'Ghyanglekh RM':          ('Ghyanglekh_RM_shp',          '#b9560f', 'Ghyanglekh'),
}
units = {n: load(asset(v[0])) for n, v in UNITS.items()}
district = load(asset('Sindhuli_district_shp'))
bagmati = load(asset('Bagmati_Province_shp'), 300)
nepal = load(asset('Nepal_shp_Municipalities'), 600)
area_box = asset('Sindhuli_district_shp').geometry().buffer(30000).bounds()
local = load(asset('Nepal_shp_Municipalities').filterBounds(area_box), 60)
countries = load(ee.FeatureCollection('USDOS/LSIB_SIMPLE/2017').filterBounds(
    ee.Geometry.Rectangle([78, 24.5, 90.5, 32])), 2000)

def find_col(g, word):
    """Find the attribute column that holds a given name."""
    for c in g.columns:
        if c != 'geometry' and g[c].astype(str).str.contains(word, case=False).any():
            return c

DIST_COL = find_col(local[[c for c in local.columns]], '^Sindhuli$') or find_col(local, 'Sindhuli')
MUN_COL = find_col(local, 'Kamalamai')
print('District column:', DIST_COL, '| Municipality column:', MUN_COL)
# If a column above is wrong, check local.head() and set it by hand here.

def osm_features():
    w, s, e, n = district.to_crs(4326).total_bounds
    bb = f'({s-0.1},{w-0.1},{n+0.1},{e+0.1})'
    q = f'''[out:json][timeout:90];(
      way["waterway"="river"]{bb};
      way["highway"~"^(trunk|primary|secondary)$"]{bb};
      node["place"~"^(city|town|village)$"]{bb};);out geom;'''
    r = requests.post('https://overpass-api.de/api/interpreter', data={'data': q},
                      headers={'User-Agent': 'sindhuli-study-map/1.0'}, timeout=120)
    r.raise_for_status()
    rows = []
    for el in r.json()['elements']:
        t = el.get('tags', {})
        name = t.get('name:en') or t.get('name', '')
        name = name if name.isascii() else ''      # avoid missing Devanagari glyphs
        if el['type'] == 'node':
            rows.append(('place', t.get('place'), name, Point(el['lon'], el['lat'])))
        elif len(el.get('geometry', [])) > 1:
            kind = 'river' if 'waterway' in t else 'road'
            rows.append((kind, t.get('highway'), name,
                         LineString([(p['lon'], p['lat']) for p in el['geometry']])))
    return gpd.GeoDataFrame(rows, columns=['kind', 'cls', 'name', 'geometry'],
                            crs=4326).to_crs(UTM)

try:
    osm = osm_features()
    print(osm.kind.value_counts())
except Exception as err:
    print('OpenStreetMap failed, maps will have no roads/towns/river names. Re-run this cell.', err)
    osm = gpd.GeoDataFrame({'kind': [], 'cls': [], 'name': []}, geometry=[], crs=UTM)

def get_dem(bounds, pixels=1500):
    xmin, ymin, xmax, ymax = bounds
    res = max(30, max(xmax - xmin, ymax - ymin) / pixels)
    w, h = int((xmax - xmin) / res) + 1, int((ymax - ymin) / res) + 1
    img = ee.Image('USGS/SRTMGL1_003').select('elevation').resample('bilinear').unmask(-9999)
    arr = ee.data.computePixels({'expression': img, 'fileFormat': 'NUMPY_NDARRAY',
        'grid': {'dimensions': {'width': w, 'height': h}, 'crsCode': UTM,
                 'affineTransform': {'scaleX': res, 'shearX': 0, 'translateX': xmin,
                                     'shearY': 0, 'scaleY': -res, 'translateY': ymax}}})
    z = arr['elevation'].astype(float)
    z[z == -9999] = np.nan
    return z, (xmin, xmin + w * res, ymax - h * res, ymax), res

# FIX: turn every boundary layer into clean polygons (run once, after the data cell)
import shapely
from shapely.ops import unary_union, polygonize

def parts(g):
    """All simple pieces inside any geometry, however deeply nested."""
    if g is None or g.is_empty:
        return []
    if hasattr(g, 'geoms'):
        return [p for x in g.geoms for p in parts(x)]
    return [g]

def as_area(g):
    pieces = parts(shapely.make_valid(g)) if g is not None else []
    polys = [p for p in pieces if p.geom_type == 'Polygon']
    if not polys:       # boundary stored as lines: build polygons from closed rings
        lines = [p for p in pieces if p.geom_type in ('LineString', 'LinearRing')]
        polys = list(polygonize(unary_union(lines))) if lines else []
    return unary_union(polys) if polys else None

def clean_layer(gdf):
    out = gdf.copy()
    out['geometry'] = gpd.GeoSeries([as_area(g) for g in out.geometry], index=out.index, crs=out.crs)
    return out[out.geometry.notna()]

def clean_single(gdf, label):
    """For one-area layers (a municipality or the district)."""
    print(label, '- types received:', sorted(set(gdf.geom_type.dropna())))
    area = as_area(unary_union(list(gdf.geometry.dropna())))
    if area is None:
        raise ValueError(f'{label}: no closed polygon found. Check this shapefile asset.')
    print(f'   area: {area.area / 1e6:,.1f} sq km')
    return gpd.GeoDataFrame(geometry=[area], crs=gdf.crs)

units = {n: clean_single(g, n) for n, g in units.items()}
district = clean_single(district, 'Sindhuli District')
bagmati, nepal, local, countries = [clean_layer(g) for g in (bagmati, nepal, local, countries)]

# 2. CARTOGRAPHY
import matplotlib.pyplot as plt, matplotlib.patheffects as pe
from matplotlib.patches import Patch, Rectangle, Polygon as MPoly, PathPatch
from matplotlib.lines import Line2D
from matplotlib.path import Path
from matplotlib.colors import LightSource, LinearSegmentedColormap, Normalize
from matplotlib.cm import ScalarMappable
from matplotlib.transforms import Bbox
from matplotlib.ticker import FixedLocator, MaxNLocator
from pyproj import Transformer
from shapely.geometry import box

plt.rcParams.update({'font.family': 'DejaVu Sans', 'pdf.fonttype': 42})
CMAP = LinearSegmentedColormap.from_list('soft', ['#7fb38a', '#b9d49b', '#eee8b5',
                                                  '#dcb97f', '#ad8462', '#efe9e4'])
SEA, LAND, FAINT = '#eef5fa', '#f3f1ec', '#8a8a85'
halo = lambda w=2.5, c='white': [pe.withStroke(linewidth=w, foreground=c)]
FW, FH = 11.69, 8.27

class Labeler:
    """Places a label only where it collides with nothing placed before."""
    def __init__(self, ax):
        self.ax = ax
        ax.figure.canvas.draw()
        self.r = ax.figure.canvas.get_renderer()
        self.used = []

    def reserve(self, x0, y0, x1, y1):          # axes fractions
        self.used.append(Bbox(self.ax.transAxes.transform([(x0, y0), (x1, y1)])))

    def add(self, x, y, s, offsets=((0, 0),), **kw):
        kw.setdefault('ha', 'center'); kw.setdefault('va', 'center')
        kw.setdefault('zorder', 9)
        frame = self.ax.get_window_extent(self.r)
        for dx, dy in offsets:
            t = self.ax.annotate(s, (x, y), xytext=(dx, dy), textcoords='offset points', **kw)
            b = t.get_window_extent(self.r).expanded(1.06, 1.15)
            inside = (b.x0 > frame.x0 and b.x1 < frame.x1 and b.y0 > frame.y0 and b.y1 < frame.y1)
            if inside and not any(b.overlaps(u) for u in self.used):
                self.used.append(b)
                return True
            t.remove()
        return False

NEAR = [(0, 0), (0, 14), (0, -14), (22, 0), (-22, 0), (0, 28), (0, -28), (30, 16), (-30, -16)]

def set_view(ax, bounds, pad):
    """Extent that fills the axes box without distorting the map."""
    xmin, ymin, xmax, ymax = bounds
    p = ax.get_position(original=True)
    ratio = p.width * FW / (p.height * FH)
    w = max((xmax - xmin) * pad, (ymax - ymin) * pad * ratio); h = w / ratio
    cx, cy = (xmin + xmax) / 2, (ymin + ymax) / 2
    ax.set_xlim(cx - w / 2, cx + w / 2); ax.set_ylim(cy - h / 2, cy + h / 2)
    ax.set_aspect('auto')
    return box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)

def degree_axes(ax, size=6.5, n=4, projected=True):
    """Coordinate ticks in degrees on all four sides."""
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    xm, ym = (x0 + x1) / 2, (y0 + y1) / 2
    if projected:
        f = Transformer.from_crs(UTM, 4326, always_xy=True).transform
        i = Transformer.from_crs(4326, UTM, always_xy=True).transform
    else:
        f = i = lambda x, y: (x, y)
    def ticks(a, b):
        return [v for v in MaxNLocator(n, steps=[1, 2, 5, 10]).tick_values(a, b) if a < v < b]
    lons = [v for v in MaxNLocator(n + 2, steps=[1, 2, 5, 10]).tick_values(f(x0, ym)[0], f(x1, ym)[0])
            if f(x0, ym)[0] < v < f(x1, ym)[0]]; lats = ticks(f(xm, y0)[1], f(xm, y1)[1])
    lat_c, lon_c = f(xm, ym)[1], f(xm, ym)[0]
    ax.xaxis.set_major_locator(FixedLocator([i(v, lat_c)[0] for v in lons]))
    ax.yaxis.set_major_locator(FixedLocator([i(lon_c, v)[1] for v in lats]))
    ax.set_xticklabels([f'{v:g}°E' for v in np.round(lons, 3)])
    ax.set_yticklabels([f'{v:g}°N' for v in np.round(lats, 3)], rotation=90, va='center')
    ax.tick_params(labelsize=size, top=True, right=True, labeltop=False, direction='out',
                   length=3, pad=1)
    ax.set_xlabel(''); ax.set_ylabel('')

def north_arrow(ax, x=0.945, y=0.9, s=0.065):
    """Two-tone north arrow in axes coordinates."""
    w = s * 0.42 * ax.get_position(original=True).height * FH / (ax.get_position(original=True).width * FW)
    tip, notch, base = (x, y + s / 2), (x, y - s / 4), y - s / 2
    for side, colour in [(-1, '#222222'), (1, 'white')]:
        ax.add_patch(MPoly([tip, (x + side * w, base), notch], transform=ax.transAxes,
                           fc=colour, ec='#222222', lw=0.9, zorder=10))
    ax.text(x, y + s / 2 + 0.008, 'N', transform=ax.transAxes, ha='center', va='bottom',
            fontsize=11, fontweight='bold', path_effects=halo(), zorder=10)

def scale_bar(ax):
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    L = min([2000, 4000, 5000, 10000, 20000], key=lambda v: abs(v - (x1 - x0) / 5))
    x, y, h = x0 + 0.04 * (x1 - x0), y0 + 0.035 * (y1 - y0), 0.008 * (y1 - y0)
    for k in range(4):
        ax.add_patch(Rectangle((x + k * L / 4, y), L / 4, h, fc='#222222' if k % 2 == 0 else 'white',
                               ec='#222222', lw=0.7, zorder=10))
    for d, s in [(0, '0'), (L / 2, f'{L/2000:g}'), (L, f'{L/1000:g} km')]:
        ax.text(x + d, y + 1.8 * h, s, ha='center', va='bottom', fontsize=7,
                path_effects=halo(), zorder=10)

def clip_path(gdf):
    v, c = [], []
    for g in gdf.geometry:
        for p in getattr(g, 'geoms', [g]):
            for ring in [p.exterior, *p.interiors]:
                xy = np.asarray(ring.coords)[:, :2]
                v += list(xy); c += [Path.MOVETO] + [Path.LINETO] * (len(xy) - 2) + [Path.CLOSEPOLY]
    return Path(v, c)

def neighbour_districts():
    if DIST_COL is None:
        return None
    g = local[[DIST_COL, 'geometry']].copy()
    g['geometry'] = g.buffer(0)
    return g.dissolve(DIST_COL).reset_index()

def label_areas(lab, gdf, col, view, skip=(), upper=False, hide=None, **kw):
    """Faint names at the visible part of each neighbouring polygon."""
    if gdf is None or col is None:
        return
    vis = [(g.intersection(view), n) for g, n in zip(gdf.geometry.buffer(0), gdf[col].astype(str))]
    if hide is not None:      # keep faint names off the study area
        vis = [(g.difference(hide.buffer((view.bounds[2] - view.bounds[0]) * 0.05)), n) for g, n in vis]
    for g, name in sorted(vis, key=lambda v: -v[0].area):
        if g.area < view.area * 0.006 or name.lower() in skip:
            continue
        p = g.representative_point() if not g.centroid.within(g) else g.centroid
        lab.add(p.x, p.y, name.upper() if upper else name.title(), offsets=NEAR[:5], **kw)

def nepal_panel(ax):
    n, b, d, c = [g.to_crs(4326) for g in (nepal, bagmati, district, countries)]
    ax.set_facecolor(SEA)
    c.plot(ax=ax, color=LAND, edgecolor='#b5b2aa', linewidth=0.4)
    n.plot(ax=ax, color='white', edgecolor='#d5d5d5', linewidth=0.1)
    b.plot(ax=ax, color='#f6c48a', edgecolor='#8c510a', linewidth=0.5)
    d.plot(ax=ax, color='#c0392b', edgecolor='black', linewidth=0.3)
    set_view(ax, (79.8, 26.2, 88.4, 30.6), 1.04)
    degree_axes(ax, 5.5, 4, projected=False)
    lab = Labeler(ax)
    for x, y, s in [(85.6, 30.0, 'CHINA'), (82.0, 26.6, 'INDIA')]:
        lab.add(x, y, s, fontsize=7, color=FAINT, style='italic')
    lab.add(82.4, 28.5, 'NEPAL', fontsize=8.5, color='#555555', fontweight='bold')
    ax.set_title('(a) Location in Nepal', fontsize=8.5, fontweight='bold', loc='left', pad=4)

def district_panel(ax, selected):
    ax.set_facecolor(SEA)
    nd = neighbour_districts()
    (nd if nd is not None else local).plot(ax=ax, color=LAND, edgecolor='#aaa79f', linewidth=0.5)
    district.plot(ax=ax, color='white', edgecolor='black', linewidth=1)
    for n in selected:
        units[n].plot(ax=ax, color=UNITS[n][1], alpha=0.8, edgecolor='white', linewidth=0.5)
    view = set_view(ax, district.total_bounds, 1.45)
    degree_axes(ax, 5.5, 3)
    lab = Labeler(ax)
    p = district.geometry.union_all()
    x0, y0, x1, y1 = p.bounds
    lab.add((x0 + x1) / 2, y0 + 0.18 * (y1 - y0), 'SINDHULI', offsets=NEAR, fontsize=7.5,
            fontweight='bold', path_effects=halo())
    label_areas(lab, nd, DIST_COL, view, skip=('sindhuli',), upper=True,
                fontsize=5.5, color=FAINT, style='italic')
    ax.set_title('(b) Sindhuli and neighbouring districts', fontsize=8.5,
                 fontweight='bold', loc='left', pad=4)

def draw_osm(ax, view):
    g = osm[osm.intersects(view)]
    if (g.kind == 'river').any():
        g[g.kind == 'river'].plot(ax=ax, color='#2874a6', linewidth=1, zorder=3)
    road = g[g.kind == 'road']
    if len(road):
        road.plot(ax=ax, color='white', linewidth=2.4, zorder=3.4)
        road.plot(ax=ax, color='#a8432a', linewidth=1.1, zorder=3.5)
    return g

def label_features(lab, g, view, study, detail):
    towns = g[(g.kind == 'place') & (g['name'] != '')].copy()
    towns['rank'] = towns.cls.map({'city': 0, 'town': 1, 'village': 2})
    towns = towns[towns.within(study) | (towns['rank'] < 2)].sort_values(['rank', 'name'])
    shown = 0
    for _, r in towns.iterrows():
        if shown >= detail:
            break
        pt = r.geometry
        opts = [(0, 7), (0, -7), (24, 0), (-24, 0)]
        if lab.add(pt.x, pt.y, r['name'], offsets=opts, fontsize=6.5, path_effects=halo()):
            lab.ax.plot(pt.x, pt.y, 's' if r['rank'] < 2 else 'o', ms=4 if r['rank'] < 2 else 2.8,
                        color='#111111', mec='white', mew=0.5, zorder=8)
            shown += 1
    for kind, colour in [('river', '#1b5276'), ('road', '#7b2d1b')]:
        lines = g[(g.kind == kind) & (g['name'] != '')]
        lengths = {n: v.geometry.intersection(view).length.sum() for n, v in lines.groupby('name')}
        for name in sorted(lengths, key=lengths.get, reverse=True)[:6]:
            parts = lines[lines['name'] == name].geometry.intersection(view)
            line = max(parts, key=lambda s: s.length)
            line = max(getattr(line, 'geoms', [line]), key=lambda s: s.length)
            for frac in (0.5, 0.3, 0.7, 0.15, 0.85):
                a = line.interpolate(max(frac - 0.04, 0), normalized=True)
                b = line.interpolate(min(frac + 0.04, 1), normalized=True)
                p = line.interpolate(frac, normalized=True)
                p0, p1 = lab.ax.transData.transform([(a.x, a.y), (b.x, b.y)])
                ang = np.degrees(np.arctan2(p1[1] - p0[1], p1[0] - p0[0]))
                ang = (ang + 90) % 180 - 90
                if lab.add(p.x, p.y, name, fontsize=6.3, color=colour, style='italic',
                           rotation=ang, rotation_mode='anchor', path_effects=halo()):
                    break

def make_map(selected, title, filename):
    fig = plt.figure(figsize=(FW, FH))
    for m, lw in [(0.008, 1.6), (0.014, 0.5)]:
        fig.add_artist(Rectangle((m * FH / FW, m), 1 - 2 * m * FH / FW, 1 - 2 * m,
                                 fill=False, lw=lw, transform=fig.transFigure))
    fig.text(0.5, 0.945, title, ha='center', fontsize=15, fontweight='bold')
    fig.text(0.5, 0.915, 'Climate and Disaster Risk Resilient Planning, Sindhuli District, '
             'Bagmati Province, Nepal', ha='center', fontsize=9.5, color='#333333')

    nepal_panel(fig.add_axes([0.045, 0.645, 0.27, 0.215]))
    district_panel(fig.add_axes([0.045, 0.34, 0.27, 0.245]), selected)
    ax = fig.add_axes([0.355, 0.085, 0.615, 0.775])
    ax.set_title('(c) Study area', fontsize=8.5, fontweight='bold', loc='left', pad=4)

    study_df = pd.concat([units[n] for n in selected])
    study = study_df.geometry.union_all()
    ax.set_facecolor(SEA)
    local.plot(ax=ax, color=LAND, edgecolor='#c4c1b9', linewidth=0.4)
    nd = neighbour_districts()
    if nd is not None:
        nd.boundary.plot(ax=ax, color='#8f8c84', linewidth=0.9, linestyle=(0, (6, 2, 1, 2)))
    view = set_view(ax, study_df.total_bounds, 1.22)

    z, ext, res = get_dem(study_df.total_bounds)
    norm = Normalize(np.nanpercentile(z, 0.5), np.nanpercentile(z, 99.5))
    rgb = LightSource(315, 45).shade(np.where(np.isnan(z), np.nanmean(z), z), cmap=CMAP,
                                     norm=norm, blend_mode='soft', vert_exag=1.6, dx=res, dy=res)
    im = ax.imshow(rgb, extent=ext, origin='upper', zorder=2, aspect='auto',
                   interpolation='bilinear')
    patch = PathPatch(clip_path(study_df), transform=ax.transData, fc='none', ec='none')
    ax.add_patch(patch); im.set_clip_path(patch)
    g = draw_osm(ax, view)
    for n in selected:
        units[n].boundary.plot(ax=ax, color='white', linewidth=3.2, zorder=4)
        units[n].boundary.plot(ax=ax, color=UNITS[n][1], linewidth=1.7, zorder=5)
    set_view(ax, study_df.total_bounds, 1.22)

    degree_axes(ax, 7, 5); scale_bar(ax); north_arrow(ax)
    lab = Labeler(ax)
    lab.reserve(0.89, 0.83, 1, 1); lab.reserve(0, 0, 0.32, 0.085)
    for n in selected:
        p = units[n].geometry.union_all().representative_point()
        lab.add(p.x, p.y, UNITS[n][2].upper(), offsets=NEAR, fontsize=10 if len(selected) > 1 else 12,
                fontweight='bold', color=UNITS[n][1], path_effects=halo(3.5))
    label_features(lab, g, view, study, detail=12 if len(selected) > 1 else 22)
    skip = [UNITS[n][2].lower() for n in selected]
    if MUN_COL:
        others = local[~local[MUN_COL].astype(str).str.lower().apply(
            lambda v: any(s in v for s in skip))]
        label_areas(lab, others, MUN_COL, view, hide=study, fontsize=6.5, color=FAINT, style='italic')
    if nd is not None:
        label_areas(lab, nd, DIST_COL, view, skip=('sindhuli',), upper=True, hide=study,
                    fontsize=9, color='#a5a29a')

    handles = [Patch(fc='white', ec=UNITS[n][1], lw=1.8,
                     label=f'{n} ({units[n].area.sum()/1e6:,.1f} km²)') for n in selected]
    handles += [
        Line2D([], [], color='#8f8c84', ls='-.', label='District boundary'),
        Line2D([], [], color='#c4c1b9', label='Local level boundary'),
        Line2D([], [], color='#2874a6', label='River'),
        Line2D([], [], color='#a8432a', label='Highway / major road'),
        Line2D([], [], marker='s', ls='', color='black', ms=4, label='Town'),
        Line2D([], [], marker='o', ls='', color='black', ms=3, label='Village')]
    fig.legend(handles=handles, title='Legend', loc='upper left', bbox_to_anchor=(0.033, 0.3),
               fontsize=6.8, title_fontsize=8.5, frameon=False, alignment='left',
               labelspacing=0.25)
    cax = fig.add_axes([0.06, 0.058, 0.23, 0.012])
    cb = fig.colorbar(ScalarMappable(norm, CMAP), cax=cax, orientation='horizontal')
    cb.ax.tick_params(labelsize=6, pad=1); cb.ax.set_title('Elevation (m)', fontsize=7, pad=2)
    fig.text(0.97, 0.025, 'Data: project boundary files; SRTM 30 m; © OpenStreetMap contributors; '
             'US Dept. of State LSIB  |  WGS 84 / UTM zone 45N', ha='right', fontsize=6, color='#555555')
    for e in ('png', 'pdf'):
        fig.savefig(f'maps/{filename}.{e}', dpi=300)
    plt.show()

# 4. LAND COVER AND HAZARD MAPS  (run after all the cells above)
import os, shutil, shapely, pandas as pd
from matplotlib.colors import to_rgba

os.makedirs('theme_maps', exist_ok=True)

HAZ_COL = ['#2c9c5a', '#f2e34c', '#f28c28', '#c0262c']
HAZ_LAB = ['Low', 'Moderate', 'High', 'Very high']
THEMES = {
    'landcover': {'title': 'Land Cover Map (2021)', 'legend': 'Land cover',
        'labels': ['Tree cover', 'Shrubland', 'Grassland', 'Cropland', 'Built-up',
                   'Bare / sparse', 'Water', 'Wetland'],
        'colors': ['#1e6b30', '#c9a227', '#c5e17a', '#f4d06f', '#d7301f',
                   '#b8b0a4', '#2b7bba', '#5ab4ac'],
        'source': 'ESA WorldCover 2021 (10 m)'},
    'landslide': {'title': 'Landslide Susceptibility Map', 'legend': 'Susceptibility',
        'labels': HAZ_LAB, 'colors': HAZ_COL,
        'source': 'Screening index: SRTM slope, CHIRPS rainfall, WorldCover, MERIT Hydro'},
    'flood': {'title': 'Flood Susceptibility Map', 'legend': 'Susceptibility',
        'labels': HAZ_LAB, 'colors': HAZ_COL,
        'source': 'Screening classes: MERIT Hydro height above nearest drainage, SRTM slope'},
}

# Screening assumptions: change these to match your method
W = {'slope': 0.50, 'rain': 0.20, 'cover': 0.20, 'stream': 0.10}   # landslide weights
BREAKS = [0.35, 0.50, 0.65]                                        # landslide class limits
HAND_M = [3, 8, 15]                                                # flood: metres above drainage

def theme_image(key):
    wc = ee.ImageCollection('ESA/WorldCover/v200').first().select('Map')
    if key == 'landcover':
        return wc.remap([10, 20, 30, 40, 50, 60, 80, 90], [0, 1, 2, 3, 4, 5, 6, 7])
    dem = ee.Image('USGS/SRTMGL1_003').select('elevation')
    slope = ee.Terrain.slope(dem)
    merit = ee.Image('MERIT/Hydro/v1_0_1')
    if key == 'flood':
        hand = merit.select('hnd')
        c = (ee.Image(0).where(hand.lte(HAND_M[2]), 1).where(hand.lte(HAND_M[1]), 2)
             .where(hand.lte(HAND_M[0]), 3))
        return c.where(slope.gt(15), 0).updateMask(dem.mask())
    rain = (ee.ImageCollection('UCSB-CHG/CHIRPS/PENTAD')
            .filterDate('1991-01-01', '2021-01-01').sum().divide(30).resample('bilinear'))
    stream = merit.select('upa').gt(10).unmask(0)          # streams draining > 10 sq km
    dist = (stream.fastDistanceTransform(256).sqrt()
            .multiply(ee.Image.pixelArea().sqrt()))
    # cover score: trees, shrub, grass, crop, built, bare, water, wetland
    cover = wc.remap([10, 20, 30, 40, 50, 60, 80, 90],
                     [0.2, 0.5, 0.6, 0.7, 0.8, 1.0, 0.0, 0.1])
    score = (slope.divide(45).min(1).multiply(W['slope'])
             .add(rain.subtract(1000).divide(1500).clamp(0, 1).multiply(W['rain']))
             .add(cover.multiply(W['cover']))
             .add(ee.Image(1).subtract(dist.divide(500)).clamp(0, 1).multiply(W['stream'])))
    return (ee.Image(0).where(score.gt(BREAKS[0]), 1).where(score.gt(BREAKS[1]), 2)
            .where(score.gt(BREAKS[2]), 3).updateMask(score.mask()))

def sample(key, bounds, pixels=1500):
    xmin, ymin, xmax, ymax = bounds
    res = max(30, max(xmax - xmin, ymax - ymin) / pixels)
    w, h = int((xmax - xmin) / res) + 1, int((ymax - ymin) / res) + 1
    arr = ee.data.computePixels({
        'expression': theme_image(key).rename('v').toFloat().unmask(-9999),
        'fileFormat': 'NUMPY_NDARRAY',
        'grid': {'dimensions': {'width': w, 'height': h}, 'crsCode': UTM,
                 'affineTransform': {'scaleX': res, 'shearX': 0, 'translateX': xmin,
                                     'shearY': 0, 'scaleY': -res, 'translateY': ymax}}})
    z = arr['v'].astype(float)
    z[z == -9999] = np.nan
    return z, (xmin, xmin + w * res, ymax - h * res, ymax), res

def inside(z, ext, res, geom):
    """Keep only the pixels whose centre is inside the polygon."""
    x = ext[0] + (np.arange(z.shape[1]) + 0.5) * res
    y = ext[3] - (np.arange(z.shape[0]) + 0.5) * res
    X, Y = np.meshgrid(x, y)
    return np.where(shapely.contains_xy(geom, X, Y), z, np.nan)

def theme_map(key, selected, filename):
    T = THEMES[key]
    fig = plt.figure(figsize=(FW, FH))
    for m, lw in [(0.008, 1.6), (0.014, 0.5)]:
        fig.add_artist(Rectangle((m * FH / FW, m), 1 - 2 * m * FH / FW, 1 - 2 * m,
                                 fill=False, lw=lw, transform=fig.transFigure))
    place = 'Study Area' if len(selected) > 1 else selected[0]
    fig.text(0.5, 0.945, f"{T['title']}: {place}", ha='center', fontsize=15, fontweight='bold')
    fig.text(0.5, 0.915, 'Climate and Disaster Risk Resilient Planning, Sindhuli District, '
             'Bagmati Province, Nepal', ha='center', fontsize=9.5, color='#333333')
    nepal_panel(fig.add_axes([0.045, 0.645, 0.27, 0.215]))
    district_panel(fig.add_axes([0.045, 0.34, 0.27, 0.245]), selected)
    ax = fig.add_axes([0.355, 0.085, 0.615, 0.775])
    ax.set_title(f"(c) {T['title']}", fontsize=8.5, fontweight='bold', loc='left', pad=4)

    study_df = pd.concat([units[n] for n in selected])
    study = study_df.geometry.union_all()
    ax.set_facecolor(SEA)
    local.plot(ax=ax, color=LAND, edgecolor='#c4c1b9', linewidth=0.4)
    nd = neighbour_districts()
    if nd is not None:
        nd.boundary.plot(ax=ax, color='#8f8c84', linewidth=0.9, linestyle=(0, (6, 2, 1, 2)))
    view = set_view(ax, study_df.total_bounds, 1.22)

    z, ext, res = sample(key, study_df.total_bounds)
    z = inside(z, ext, res, study)
    rgba = np.zeros(z.shape + (4,))
    for i, c in enumerate(T['colors']):
        rgba[z == i] = to_rgba(c)
    ax.imshow(rgba, extent=ext, origin='upper', zorder=2, aspect='auto', interpolation='nearest')

    g = draw_osm(ax, view)
    for n in selected:
        units[n].boundary.plot(ax=ax, color='white', linewidth=3, zorder=4)
        units[n].boundary.plot(ax=ax, color='#111111', linewidth=1.3, zorder=5)
    set_view(ax, study_df.total_bounds, 1.22)
    degree_axes(ax, 7, 5); scale_bar(ax); north_arrow(ax)

    lab = Labeler(ax)
    lab.reserve(0.89, 0.83, 1, 1); lab.reserve(0, 0, 0.32, 0.085)
    for n in selected:
        p = units[n].geometry.union_all().representative_point()
        lab.add(p.x, p.y, UNITS[n][2].upper(), offsets=NEAR, fontsize=10,
                fontweight='bold', color='#111111', path_effects=halo(3.5))
    label_features(lab, g, view, study, detail=8 if len(selected) > 1 else 14)
    if MUN_COL:
        skip = [UNITS[n][2].lower() for n in selected]
        others = local[~local[MUN_COL].astype(str).str.lower().apply(
            lambda v: any(s in v for s in skip))]
        label_areas(lab, others, MUN_COL, view, hide=study, fontsize=6.5,
                    color=FAINT, style='italic')

    # Legends: classes (with % of mapped area) and map symbols
    total = max(np.isfinite(z).sum(), 1)
    classes = [Patch(fc=c, ec='#444444', lw=0.5, label=f'{l} ({(z == i).sum() / total:.1%})')
               for i, (l, c) in enumerate(zip(T['labels'], T['colors']))]
    symbols = [Line2D([], [], color='#111111', label='Local level (study)'),
               Line2D([], [], color='#c4c1b9', label='Other local level'),
               Line2D([], [], color='#8f8c84', ls='-.', label='District boundary'),
               Line2D([], [], color='#2874a6', label='River'),
               Line2D([], [], color='#a8432a', label='Major road'),
               Line2D([], [], marker='s', ls='', color='black', ms=4, label='Town'),
               Line2D([], [], marker='o', ls='', color='black', ms=3, label='Village')]
    for handles, head, x in [(classes, T['legend'], 0.03), (symbols, 'Symbols', 0.18)]:
        fig.legend(handles=handles, title=head, loc='upper left', bbox_to_anchor=(x, 0.29),
                   fontsize=7, title_fontsize=8.5, frameon=False, alignment='left')
    fig.text(0.97, 0.025, f"Data: {T['source']}; © OpenStreetMap contributors; project boundary "
             'files  |  WGS 84 / UTM zone 45N', ha='right', fontsize=6, color='#555555')
    for e in ('png', 'pdf'):
        fig.savefig(f'theme_maps/{filename}.{e}', dpi=300)
    plt.show()

def area_table():
    """Hectares of every class in every local level."""
    rows = []
    for key, T in THEMES.items():
        for n in UNITS:
            geom = units[n].geometry.union_all()
            z, ext, res = sample(key, units[n].total_bounds)
            z = inside(z, ext, res, geom)
            total = max(np.isfinite(z).sum(), 1)
            for i, label in enumerate(T['labels']):
                count = (z == i).sum()
                rows.append({'theme': key, 'local_level': n, 'class': label,
                             'area_ha': round(count * res * res / 1e4, 1),
                             'percent': round(100 * count / total, 2)})
    return pd.DataFrame(rows)

