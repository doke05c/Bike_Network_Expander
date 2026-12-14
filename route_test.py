import networkx as nx #backbone of graph/network analysis uses NetworkX
#MUST PIP INSTALL NETWORKX IN TERMINAL

import xml.etree.ElementTree as ET #process and build XML documents (parent class of KML)

import geopandas as gpd #works out geometry of kml file, loads data
#MUST PIP INSTALL GEOPANDAS IN TERMINAL

import shapely
from shapely.geometry import Point, LineString, MultiLineString #import both types of Lines, multi and single
                                                                #import Point
#MUST PIP INSTALL SHAPELY IN TERMINAL

import zipfile #unzip KMZ into KML

import os #access system environment

import folium
from folium.plugins import PolyLineTextPath #create visuals/map for directional streets
#MUST PIP INSTALL FOLIUM, MATPLOTLIB, MAPCLASSIFY IN TERMINAL

import math #calculate angles/trig

import pydeck as pdk #switched to pydeck to render arrows/line objects to html, should be more space-efficient
#MUST PIP INSTALL PYDECK

import pandas as pd #manip and edit tabular data
#MUST PIP INSTALL PANDAS

import argparse #command line options

from web_export import export_web #writes the map data (network + vector tiles) into UrbanBlogs, see web_export/

#parse options first so a missing/wrong UrbanBlogs path fails right away, not after the slow network build
parser = argparse.ArgumentParser(description="Build the weighted NYC bike network and write the Bikeable Radius map data into an UrbanBlogs checkout.")
parser.add_argument("--urbanblogs", required=True, metavar="DIR",
                    help="path to your UrbanBlogs checkout (differs per machine). the map data is written to DIR/src/bike_network/")
parser.add_argument("--gpkg", default="NYC_Bike_Lanes_in_Full_LION_Network_edited_for_URBP7873D_Dec_9_2026_2.0.gpkg",
                    help="LION GeoPackage to build the network from (default: %(default)s)")
args = parser.parse_args()

urbanblogs_dir = os.path.abspath(os.path.expanduser(args.urbanblogs))
if not os.path.isfile(os.path.join(urbanblogs_dir, ".eleventy.js")) or not os.path.isdir(os.path.join(urbanblogs_dir, "posts")):
    parser.error(f"--urbanblogs {args.urbanblogs!r} doesn't look like an UrbanBlogs checkout (no .eleventy.js and posts/ in {urbanblogs_dir})")
if not os.path.isfile(args.gpkg):
    parser.error(f"--gpkg {args.gpkg!r} not found")

#create layer for LION database with projected coordinate system
#reads geometry, attributes, and crs of gpkg
gdf = gpd.read_file(args.gpkg)

print("CRS:", gdf.crs)
print("EPSG:", gdf.crs.to_epsg())
print("Units:", gdf.crs.axis_info[0].unit_name)
#EPSG:2263 - NAD83 / New York Long Island (ftUS)

#ensure geometries are strictly single LineStrings (explode MultiLineStrings)
gdf = gdf[gdf.geometry.type.isin(['LineString', 'MultiLineString'])].explode(index_parts=False)

#BIKE DIRECTION CORRECTIONS: bike lanes whose direction is wrong in the LION data (the GeoPackage itself is not changed)
bike_direction_fixes = [
    #(SegmentID, correct BIKE_TRAFDIR: TW two-way / FT / TF, note)
    ('0276791', 'TW', 'Williamsburg Bridge path, Suffolk St to Clinton St: LION has eastbound only, but there is a lane each way'),
]
for seg_id, bike_dir_fix, note in bike_direction_fixes:
    match = gdf['SegmentID'].astype(str).str.strip() == seg_id
    if not match.any():
        print(f"WARNING: bike direction fix skipped, segment {seg_id} not in this GeoPackage ({note})")
    gdf.loc[match, 'BIKE_TRAFDIR'] = bike_dir_fix

#BIKE LANE CORRECTIONS: streets whose lane type is out of date or wrong in LION. blocks are listed in order along the street
bike_lane_fixes = [
    #(SegmentIDs, correct BikeLane code (' 1' = class I, ' 2' = class II, ' 8' = bike boulevard, see lane_class_multipliers; '' = no bike lane), correct BIKE_TRAFDIR, note)
    (['0036560', '0036550', '0036414'], ' 1', 'TF', '2 Av, E 68 St to E 65 St: protected since Jun 2019, one-way southbound (3-8 pm the parking lane becomes a traffic lane)'),
    #1 Av beside and above the tunnel (E 41 St to E 49 St): LION is behind NYC bike route data, which dates the rebuild to Oct 2024. the tunnel itself is right in LION (class I)
    (['0035895', '0347796', '0347797', '0036104', '0036108', '0146121', '0146123', '0347857', '0347858', '0146122', '0147499'],
     ' 1', 'FT', '1 Av, E 36 St to E 37 St, and on the street above the tunnel E 41-42, E 43-44 and E 46 to just past E 48 St: protected, one-way northbound'),
    (['0036361'], ' 1', 'FT', '1 Av, E 55 St to E 56 St: protected since Dec 2016, one-way northbound (LION has a sharrow)'),
    (['0147490', '0193764', '0147483'], ' 2', 'FT', '1 Av, just before E 41 St and E 42 St to about E 43 St, on the street above the tunnel: buffered lane at the curb, not protected'),
    (['0192293', '0192292'], ' 2', 'TF', '2 Av, E 60 St to E 59 St: three signalized crossings through Queensboro Bridge traffic, only the islands between them are protected'),
    (['0036368', '0036263', '0036260', '0036258', '0036256', '0036250', '0036248', '0036246', '0036129', '0330495', '0330494', '0328552',
      '0036116', '0036114', '0036112', '0036110', '0036101', '0036098', '0035944'],
     ' 1', 'TF', '2 Av, E 59 St to E 42 St: protected the whole way, one-way southbound'),
    (['0024672', '0029952', '0029955', '0029960', '0196607', '0196608', '0030112', '0196451', '0196452', '0030126', '0249244', '0249245',
      '0030212', '0030215', '0030217', '0030330', '0030339', '0030344', '0030347', '0030512'],
     ' 1', 'TW', 'Flushing Av, Navy St to Williamsburg St W: two-way protected path (replaces the older painted lane beside it)'),
    (['9005039', '9005040', '9005041', '0024671', '0162993', '0162992', '0162994', '0162966', '0162967', '0024635', '0122056', '0122057',
      '0024641', '0127278', '0127279', '0115101', '0115102'],
     ' 1', 'TW', 'Navy St, Sands St to Ashland Pl: two-way protected lane'),
    (['0324111', '0324112', '0293298', '0293299', '0029903', '0257659', '0257660', '0028976', '0028960'],
     ' 1', 'TW', 'Ashland Pl, the whole street: two-way protected lane, continuing Navy St'),
    (['0250751', '0032982'], ' 1', 'TF', 'Broadway, E 23 St to E 21 St: protected, one-way southbound'),
    (['0032979', '0310026', '0310025', '0032827', '0032809'], ' 1', 'TW', 'Broadway, E 21 St to E 17 St: bike boulevard, two-way'),
    (['0033016', '0330361', '0330362', '0033879', '0033881', '0033903', '0033905', '0033907'], ' 1', 'TW', 'Broadway, W 25 St to W 32 St: two-way for bikes since May 2023 (LION has southbound only)'),
    (['0145632', '0338418'], ' 1', 'TW', 'McGuinness Blvd west side, Freeman St to the Pulaski Bridge entrance: two-way protected, continuing the path from Green St (LION has a southbound sharrow)'),
    #31 St timeline: part built Aug 2025, halted by a lawsuit (struck down Dec 2025), redesigned Apr 2026, built from May 2026, opened by Aug 2026.
    #Newtown Av to 20 Av is planned for 2027: NOT built, leave it out until it is
    (['0067399', '0067509', '0067534', '0067540', '0067650', '0067665', '0067667', '0067776', '0067791', '0067901', '0067903'],
     ' 1', 'TW', '31 St (Astoria), Northern Blvd to Newtown Av: parking-protected lane each way'),
    (['9009911', '0172581'], ' 1', 'TW', 'Queens Plaza North, between 23 St and Crescent St: two-way protected path since Oct 2010 (LION still has the older class III signed route)'),
    (['0037180', '0343074', '0343071', '0292107', '0292103', '0292102', '0292093', '0292092'],
     ' 1', 'TW', 'Terrace Dr (the 72 St crossing in Central Park), the pieces LION has as class II: car-free park drive, class I like the pieces between them'),
    (['0115271'], ' 1', 'TF', 'East Dr (Central Park), the one-way piece at Terrace Dr that LION has as class III: class I like the East Dr pieces beside it'),
    #Vernon Blvd has a two-way protected lane on the west side and a northbound sharrow on the other. LION alternates class I, II and combos for that same layout;
    #checked against NYC bike route data, OSM and the 2024 aerial. Borden Av to 46 Av (none, then sharrows) and along Queensbridge Park (sharrows) are right in LION
    (['0036711', '0036713', '0036715', '0036722', '0036725', '0036738'],
     ' 1', 'TW', 'Vernon Blvd, 46 Av to Queens Plaza South, the pieces LION has as combo I + III: two-way protected'),
    (['0165801', '0165799', '0165800', '0183676', '0183675', '0221435', '0221434'],
     ' 1', 'TW', 'Vernon Blvd under the Queensboro Bridge, Queens Plaza South to North: two-way lane at the curb (LION has the 2013 painted lane + sharrow)'),
    (['9006833', '0323606', '0323605', '0323603', '0323602', '0129649', '0067196', '0067325', '0067335', '0359534', '0359533', '0067354',
      '0067455', '0067457', '0067460', '0242333'],
     ' 1', 'TW', 'Vernon Blvd, 40 Av to Hallets Cove, the pieces LION has as class II or combo I + III: two-way protected (beside Rainey Park since Jun 2024)'),
    (['0068483'], ' 6', 'TW', 'Vernon Blvd / Main Av, the bend to Welling Ct: painted lane southbound, sharrow northbound (LION has sharrows both ways)'),
    #Pike St, the mall south of Madison St: a one-way path on each side of it (2024 aerial, OpenStreetMap, NYC bike route data). LION only draws the
    #southbound one (PIKE STREET GREENWAY). the northbound one goes on the northbound roadway, as in the NYC data: that meets Cherry St's class I
    #connector at one end and the northbound lane north of Madison St at the other. making the greenway two-way instead would end it on the wrong side
    (['9006496', '9006497', '9006498', '9006499', '9006500', '9008005', '9008006', '9008007', '9008008', '9008009', '9008010'],
     ' 1', 'TF', 'Pike St, Cherry St to Madison St: the northbound path on the east side of the mall'),
    (['0024149'], ' 1', 'TF', 'Pike St, Madison St to Henry St: northbound lane is protected'),
    (['0067680'], ' 1', 'TW', '31 Av (Astoria), 23 St to Crescent St: two-way protected since Dec 2024'),
    (['0067777', '0067779', '0067781', '0067896'], ' 8', 'TW', '31 Av, 31 St to 35 St: bike boulevard (shared lane eastbound, painted lane westbound)'),
    (['0067991', '0067993', '0067995', '0067998', '0068117', '0068107', '0068111', '0068113', '0068115', '0068238',
      '9001169', '9001170', '9001171', '9001172', '9001173', '9001174', '9001175', '9001176',
      '9001177', '9001178', '9001179', '9001180', '9001181', '9001182', '9001183'],
     ' 1', 'TW', '31 Av, Steinway St to 51 St: two-way protected, built Sep-Nov 2026'),
    #Borinquen Pl runs straight into Grand St (Brooklyn). LION alternates class I and II block by block; checked against NYC bike route data, OSM and the 2024 aerial.
    #many corners have a short shared stretch (turn lane or bus stop), which isn't counted against the block
    (['0334641', '0256711'], ' 3', 'TF', 'Borinquen Pl, S 2 St to Rodney St, westbound side: sharrow in the right-turn lane, no bike lane (eastbound is protected)'),
    (['0031100'], ' 1', 'TW', 'Borinquen Pl, Keap St to S 1 St: protected lane each way'),
    (['0031123', '0031264', '0031404', '0044196', '0110462'], ' 1', 'TW', 'Grand St (Brooklyn), the blocks between Union Av and Waterbury St that LION has as class II: protected lane each way, like the blocks between them'),
    (['0044353', '0044498'], ' 5', 'TW', 'Grand St, Catherine St to Vandervoort Av: only about half is protected, the rest is loading docks, driveways and shared lanes'),
]
#the Brooklyn Bridge walking path carries no bikes; the bike path runs beside it on the roadway ('BROOKLYN BRIDGE', class I).
#0299126 is left out: despite its name it's the last bit of the SHARED path on Adams St, at Tillary St
shared_path_at_tillary = '0299126'
is_bb_walk = ((gdf['Street'].astype(str).str.strip() == 'BROOKLYN BRIDGE PEDESTRIAN PATH') & (gdf['BikeLane'].fillna('').astype(str).str.strip() != '')
              & (gdf['SegmentID'].astype(str).str.strip() != shared_path_at_tillary))
bike_lane_fixes.append((sorted(set(gdf.loc[is_bb_walk, 'SegmentID'].astype(str).str.strip())), '', '', 'Brooklyn Bridge walking path: no bike lane'))
#same on the Pulaski Bridge: the westerly path is for walking only, bikes use the 'PULASKI BRIDGE BIKE PATH' beside it. LION has both as class I
is_pulaski_walk = gdf['Street'].astype(str).str.strip() == 'PULASKI BRIDGE PEDESTRIAN PATH'
bike_lane_fixes.append((sorted(set(gdf.loc[is_pulaski_walk, 'SegmentID'].astype(str).str.strip())), '', '', 'Pulaski Bridge walking path: no bike lane'))
for seg_ids_fix, lane_fix, bike_dir_fix, note in bike_lane_fixes:
    ids = gdf['SegmentID'].astype(str).str.strip()
    missing = set(seg_ids_fix) - set(ids)
    if missing or not seg_ids_fix:
        print(f"WARNING: bike lane fix incomplete, segments {sorted(missing)} not in this GeoPackage ({note})")
    gdf.loc[ids.isin(seg_ids_fix), 'BikeLane'] = lane_fix
    gdf.loc[ids.isin(seg_ids_fix), 'BIKE_TRAFDIR'] = bike_dir_fix

#REMOVED SEGMENTS: lines that don't exist as a way through. taken out of the network and off the map
removed_segments = [
    #(SegmentIDs, note)
    (['0306127', '0306128', '0251893'], 'Hell Gate Bridge "path": a rail bridge, no way across for people'),
    (['0162756', '0162757', '0162734'], "Brooklyn Bridge at Adams St: made-up connectors (LION type F) from the roadways on both sides into the bridge's bike and walking paths"),
    (['0134813'], 'Brooklyn Bridge approach: made-up connector from the elevated bike path down to Cadman Plaza East'),
    (['0277236', '0277239'], 'Manhattan College footbridge over Manhattan College Pkwy: not connected to the road, and nothing else is attached to it'),
    (['0321448', '0321449', '0165125', '0165127', '0165182', '0165181'], 'Eagle St "through" the Pulaski Bridge ramp: made-up (LION type F), the street stops on each side'),
    (['0235728', '0321454', '0321455', '0165174', '0165184', '0165185'], 'Dupont St "through" the Pulaski Bridge ramp: made-up (LION type F), the street stops on each side'),
    (['0149912', '0158338'], 'Pulaski Bridge car off-ramp to McGuinness Blvd: cars only, bikes use the path beside it'),
]
for seg_ids_gone, note in removed_segments:
    gone = gdf['SegmentID'].astype(str).str.strip().isin(seg_ids_gone)
    if gone.sum() < len(seg_ids_gone):
        print(f"WARNING: segment removal incomplete, not all of {seg_ids_gone} are in this GeoPackage ({note})")
    gdf = gdf[~gone]

#NODE JOINS: places that meet in real life but have two separate LION nodes a few feet apart, so nothing connects there
manual_node_joins = [
    #(LION node ID to replace, LION node ID to use instead, note)
    ('9055104', '9060319', 'Pulaski Bridge bike path entrance: meets the McGuinness Blvd path coming up from Freeman St (6 ft apart in LION)'),
]
for old_node, new_node, note in manual_node_joins:
    nodes_here = set(gdf['NodeIDFrom']) | set(gdf['NodeIDTo'])
    if old_node not in nodes_here or new_node not in nodes_here:
        print(f"WARNING: node join skipped, {old_node} or {new_node} not in this GeoPackage ({note})")
        continue
    gdf[['NodeIDFrom', 'NodeIDTo']] = gdf[['NodeIDFrom', 'NodeIDTo']].replace(old_node, new_node)

#--------------------------------------------------------------------------
#DISALLOWED CROSSINGS
#segments only connect where they share a LION node (NodeIDFrom/NodeIDTo), never just because their lines overlap.
#BUT LION also puts a shared node where one street passes OVER or UNDER another (a bridge over a greenway, a ped
#overpass over a street, an underpass). it tells those apart with NodeLevelF/NodeLevelT: the level of the segment at
#each end. M = ground, letters after M are above ground (Q, U, Y...), before M below (I, E...), * = generic/fake
#segment with no level. so a crossing is only allowed when the segments meet at the SAME level.
#
#the disallowed list has 4 parts:
#   1. automatic (level check): a node where 2+ levels each have a street passing through (2+ passable ends each).
#      the node is split per level, so e.g. the Brooklyn Bridge path no longer connects to Pearl St below it.
#      a generic '*' segment joins the level of a same-named street at that node, otherwise ground (M).
#      a single end at a different level (W 155 St climbing onto its viaduct) is a level CHANGE, not a crossing: kept.
#   2. manual_disallowed_crossings: false crossings the level data misses (both sides coded at the same level)
#   3. manual_segment_splits: the same, but by segment, for when both sides have the same street name and level
#   4. manual_allowed_crossings: nodes the level check splits but that really are connected
#--------------------------------------------------------------------------
manual_disallowed_crossings = [
    #(LION node ID, street on one side, street on the other, note). at that node the two named streets won't connect
    #to each other (each still connects to itself, so it keeps running straight through). for a street stacked on top of
    #itself, give its name twice: its levels won't connect to each other there
    ('9031609', 'HUDSON RIVER GREENWAY', 'PEDESTRIAN OVERPASS', 'W 138 St overpass to Riverbank State Park: passes over the greenway, no stairs or ramp down to it'),
    ('9060413', 'WEST 134 STREET', 'WEST 134 STREET', 'upper W 134 St (Riverside Dr viaduct) and lower W 134 St (12 Av) are drawn on top of each other and share this dead end'),
    #all checked against OpenStreetMap: one side is on a bridge or in a tunnel there, and the two share no point
    ('9030338', 'COLLEGE POINT BOULEVARD', 'FLUSHING BRDG PED AND BIKE PATH', 'path is up on the bridge; get on at Prince St'),
    ('9030339', 'COLLINS PLACE', 'FLUSHING BRDG PED AND BIKE PATH', 'same bridge, 200 ft further: still up above the street'),
    ('9031102', 'EAST TREMONT AVENUE', 'HUTCHINSON RIVER GREENWAY', 'greenway passes under the avenue'),
    ('9033793', 'NEREID AVENUE', 'BRONX RIVER GREENWAY', 'avenue is a bridge over the greenway'),
    ('9068076', 'BRUCKNER BOULEVARD', 'CONCRETE PLANT PARK GREENWAY', 'greenway is in a tunnel under the boulevard'),
    ('0084929', 'BARTOW AVENUE', 'HUTCHINSON RIVER GREENWAY', 'greenway is on a bridge over this roadway of Bartow Av'),
    ('0092500', 'BARTOW AVENUE', 'HUTCHINSON RIVER GREENWAY', 'same bridge, over the other roadway'),
    ('9056248', 'FURMAN STREET', 'SQUIBB PARK BRIDGE', 'footbridge over the street'),
    ('9048269', 'EAST 161 STREET', 'MACOMBS DAM BRDG PEDESTRIAN PATH', 'walkway is above the street, only stairs nearby'),
]
manual_segment_splits = [
    #(LION node ID, SegmentIDs, note). at that node these segments connect only to each other, not to anything else there
    ('9031754', ('0239598', '0302458'), 'Manhattan Bridge bike path passes over Sands St: no way on or off here'),
    ('9048242', ('0302458', '0345515'), 'Manhattan Bridge bike path passes over the foot of its own exit loop: bikes have to ride the loop to reach the street'),
]
manual_allowed_crossings = [
    #(LION node ID, note). every segment at this node stays connected, even if the level check would split it
]

#looks like a bridge/overpass by name or roadway type (RW_TYPE 3 = bridge). 'BRIDGE STREET', 'BAINBRIDGE AVENUE' etc
#are ordinary streets and don't count
bridge_name = r'\b(?:BRIDGE|BRDG|BR)\b(?! (?:STREET|ST|PLAZA|PARK|ROAD|AVENUE|AVE|PLACE|PL|LANE|DRIVE)\b)|OVPS|OVERPASS|FOOTBRIDGE|VIADUCT|HIGH LINE'

def plan_crossings(df):
    """returns (from_key, to_key, report). keys are the node ids the graph uses: the LION node id, or 'node@level' /
    'node|street' where a node is split. report = one record per listed crossing, with street names, for checking"""
    df = df.reset_index(drop=True)   #explode() repeats index labels; work by position
    n = len(df)
    street = df['Street'].fillna('').astype(str).str.strip().values
    passable = ((df['BikeLane'].fillna('').astype(str).str.strip() != '') |
                (df['NonPed'].fillna('').astype(str).str.strip().str.upper() != 'V')).values
    bridge = ((df['RW_TYPE'].astype(str).str.strip() == '3') |
              pd.Series(street).str.contains(bridge_name, regex=True)).values
    ends = pd.concat([
        pd.DataFrame({'row': range(n), 'end': 0, 'node': df['NodeIDFrom'].values,
                      'lvl': df['NodeLevelF'].fillna('*').astype(str).str.strip().values,
                      'x': df['XFrom'].values, 'y': df['YFrom'].values}),
        pd.DataFrame({'row': range(n), 'end': 1, 'node': df['NodeIDTo'].values,
                      'lvl': df['NodeLevelT'].fillna('*').astype(str).str.strip().values,
                      'x': df['XTo'].values, 'y': df['YTo'].values}),
    ], ignore_index=True)
    ends['street'] = street[ends['row']]
    ends['passable'] = passable[ends['row']]
    ends['bridge'] = bridge[ends['row']]
    keys = [list(df['NodeIDFrom'].values), list(df['NodeIDTo'].values)]
    report = []

    p = ends[ends['passable']]
    real = p[p['lvl'] != '*']
    n_lvls = real.groupby('node')['lvl'].nunique()
    cand = set(n_lvls[n_lvls > 1].index)
    cand |= set(p.loc[p['lvl'] == '*', 'node']) & set(real.loc[real['lvl'] != 'M', 'node'])   #generic next to a bridge/tunnel
    allowed = {str(a[0]) for a in manual_allowed_crossings}
    manual = {}
    for entry in manual_disallowed_crossings:
        manual.setdefault(str(entry[0]), []).append(entry)
    by_node = {node: g for node, g in ends[ends['node'].isin(cand | set(manual))].groupby('node')}

    def streets_by_level(g):
        return {lvl: sorted(set(gg['street'])) for lvl, gg in g[g['passable']].groupby('eff')}

    for node, g in by_node.items():
        g = g.copy()
        #effective level: '*' joins a same-named street's level at this node, else ground
        named = g[g['lvl'] != '*'].groupby('street')['lvl'].agg(lambda s: s.mode().iloc[0]).to_dict()
        g['eff'] = [named.get(s, 'M') if l == '*' else l for l, s in zip(g['lvl'], g['street'])]
        if node in cand:
            counts = g[g['passable']].groupby('eff').size()
            big = set(counts[counts >= 2].index)
            pt = {'node': node, 'x': float(g['x'].iloc[0]), 'y': float(g['y'].iloc[0]), 'levels': streets_by_level(g)}
            if len(big) >= 2 and node not in allowed:
                #a real grade-separated crossing: split the node per level. a lone end at another level joins the
                #same-named street's level if there is one, otherwise it stays on its own
                big_street = {s: l for l in big for s in g.loc[g['eff'] == l, 'street']}
                for (_, r), lvl in zip(g.iterrows(), g['eff']):
                    key_lvl = lvl if lvl in big else big_street.get(r['street'], lvl)
                    keys[r['end']][r['row']] = f'{node}@{key_lvl}'
                report.append({**pt, 'kind': 'blocked'})
            elif node not in manual:   #(a manual entry is reported below instead)
                report.append({**pt, 'kind': 'allowed' if node in allowed else 'level_change'})
        for entry in manual.get(node, []):
            _, a, b = entry[0], entry[1].strip().upper(), entry[2].strip().upper()
            for _, r in g.iterrows():
                if r['street'].upper() in (a, b):
                    keys[r['end']][r['row']] = f"{keys[r['end']][r['row']]}|{r['street'].upper() if a != b else r['eff']}"
            report.append({'node': node, 'x': float(g['x'].iloc[0]), 'y': float(g['y'].iloc[0]), 'kind': 'manual',
                           'levels': {'': sorted({a, b})}, 'note': entry[3] if len(entry) > 3 else ''})

    seg_id = df['SegmentID'].astype(str).str.strip().values
    for node, segs, note in manual_segment_splits:
        g = ends[ends['node'] == node]
        mine = g[[seg_id[r] in segs for r in g['row']]]
        if len(mine) != len(segs):
            print(f"WARNING: segment split at node {node} doesn't match this GeoPackage ({note})")
            continue
        for _, r in mine.iterrows():
            keys[r['end']][r['row']] = f"{node}|{'+'.join(segs)}"
        report.append({'node': node, 'x': float(g['x'].iloc[0]), 'y': float(g['y'].iloc[0]), 'kind': 'manual',
                       'levels': {'': sorted(set(g['street']))}, 'note': note})

    #for checking only (not changed): bridges/overpasses that cross another street at one shared node with BOTH coded
    #at the same level. most are real bridge landings, but a mislabelled crossing would hide in here
    rest = p[~p['node'].isin(cand | set(manual) | {e[0] for e in manual_segment_splits}) & (p['lvl'] != '*')]
    one_lvl = rest.groupby('node')['lvl'].nunique()
    rest = rest[rest['node'].isin(one_lvl[one_lvl == 1].index)]
    for node, g in rest.groupby('node'):
        if len(g) < 4 or g['bridge'].sum() < 2:
            continue
        other = g.loc[~g['bridge'], 'street'].value_counts()
        if len(other) and other.max() >= 2:
            report.append({'node': node, 'x': float(g['x'].iloc[0]), 'y': float(g['y'].iloc[0]), 'kind': 'same_level_bridge',
                           'levels': {g['lvl'].iloc[0]: sorted(set(g['street']))}})
    return keys[0], keys[1], report

node_from_key, node_to_key, crossing_report = plan_crossings(gdf)
gdf['node_from_key'], gdf['node_to_key'] = node_from_key, node_to_key

#level of each segment for the map page, as one letter (M = ground, see above). where a viaduct and the street under it are
#drawn on exactly the same line, the page uses this to put a clicked point on the street, and offers the viaduct as a switch.
#a segment that changes level counts as the level furthest from ground. '*' = made-up centerline of a divided street (generic/fake)
def segment_level(seg_type, level_from, level_to):
    ends = [str(l).strip() for l in (level_from, level_to) if str(l).strip() not in ('', '*', 'nan', 'None')]
    if str(seg_type).strip() in ('G', 'F') or not ends:
        return '*'
    return max(ends, key=lambda l: abs(ord(l[0]) - ord('M')))[0]
segment_levels = {str(sid).strip(): segment_level(t, a, b) for sid, t, a, b in
                  zip(gdf['SegmentID'], gdf['SegmentTyp'], gdf['NodeLevelF'], gdf['NodeLevelT'])}
#borough of each segment, as one digit (1 Manhattan, 2 Bronx, 3 Brooklyn, 4 Queens, 5 Staten Island, 0 = outside the city), so the
#page's address search can tell apart intersections that exist in more than one borough (Broadway & 42 St)
segment_boros = {str(sid).strip(): str(int(l if pd.notna(l) else r if pd.notna(r) else 0))
                 for sid, l, r in zip(gdf['SegmentID'], gdf['LBoro'], gdf['RBoro'])}
for kind in ('blocked', 'manual', 'allowed', 'level_change', 'same_level_bridge'):
    print(f"crossings: {kind}: {sum(r['kind'] == kind for r in crossing_report)}")

#restrict columns to only necessary
keep_cols = [
    'Street', 'SegmentID', 'NodeIDFrom', 'NodeIDTo', 'node_from_key', 'node_to_key',
    'TrafDir', 'BikeLane', 'BIKE_TRAFDIR', 'NonPed',
    'POSTED_SPEED', 'Number_Travel_Lanes', 'StreetWidth_Min',
    'RW_TYPE', 'SegmentTyp', 'LBoro',
    'geometry'
]
gdf = gdf[keep_cols]

#SET BASE WEIGHTS, SUBJECT TO CHANGE
class_1_weight = 1.0 #class I bike lanes (full PBLs) are 'weight-free': they do not carry any added "difficulty" in moving thru the network
class_2_weight = 2.0 #class II bike lanes (painted lanes) will be considered 'twice as hard' to move thru compared to class I
class_3_weight = 5.0 #class III bike lanes (sharrows) will be considered '5x harder' to move thru compared to class I
class_4_weight = 8.0 #class IV is just a label used for internal consistency here.
                        #in this context, it refers to streets with NO signage of bike use at all. they will be considered
                        #'8x harder' to move thru compared to class I
ped_weight = 2.5 #pedestrian-only paths (TrafDir 'P') with NO bike lane marked. considered '2.5x harder' to move thru
                    #compared to class I. (ped paths that DO carry a bike lane keep their bike lane class weight)
ferry_crossing_points = 6000.0 #Staten Island Ferry: riders aren't moving under their own power, so its length doesn't count. instead
                    #boarding it, from either side, costs this many points all at once, for the wait (about 7 min at 10 mph, 880 ft of class I a minute)
impassable_weight = math.inf #vehicle-only segments (NonPed 'V', e.g. highways) with NO bike lane marked: can't be biked at all.
                                #exported as null (can't travel that way) to the map


#see documentation on how bike lane sub-classes convert to weight multipliers
lane_class_multipliers = {
    ' 1': class_1_weight, #C I
    ' 2': class_2_weight, #C II
    ' 3': class_3_weight, #C III
    ' 4': class_2_weight, #ped bridge
    ' 5': class_1_weight * 0.5 + class_2_weight * 0.5, #combo class I and II
    ' 6': class_2_weight * 0.5 + class_3_weight * 0.5, #combo class II and III
    # NO SEGMENTS OF SUB-CLASS 7, NO WEIGHT SYSTEM ASSIGNED
    ' 8': class_1_weight * 0.75 + class_3_weight * 0.25, #combo class I and III
    ' 9': class_1_weight * 0.5 + class_2_weight * 0.5, #combo class II and I
    '10': class_1_weight * 0.75 + class_3_weight * 0.25, #combo class III and I
    '11': class_2_weight * 0.5 + class_3_weight * 0.5, #combo class III and II
}

#map multipliers (default to default street if missing) and calculate final edge weight using length attribute
gdf['length_ft'] = gdf.geometry.length

#bike and road weights are separate
gdf['bike_mult'] = gdf['BikeLane'].map(lane_class_multipliers).fillna(class_4_weight)
is_ferry = gdf['Street'].astype(str).str.strip() == 'STATEN ISLAND FERRY ROUTE'   #(still drawn as class I)
gdf.loc[is_ferry, 'bike_mult'] = 0.0
gdf['bike_weight'] = gdf['length_ft'] * gdf['bike_mult']
gdf['bike_weight_rev'] = gdf['bike_weight']
#the whole fare is on boarding: the first segment at each end, in the direction that leaves the dock. the rest of the line, and
#getting off, is free. (the line is one chain of segments that only meets other bikeable streets at its two docks)
ferry_ends = pd.concat([gdf.loc[is_ferry, 'node_from_key'], gdf.loc[is_ferry, 'node_to_key']]).value_counts()
ferry_docks = set(ferry_ends[ferry_ends == 1].index)
if is_ferry.any() and (len(ferry_docks) != 2 or ferry_ends.max() > 2):
    print(f"WARNING: the Staten Island Ferry line is no longer one single chain (docks: {sorted(ferry_docks)}); check its crossing points")
gdf.loc[is_ferry & gdf['node_from_key'].isin(ferry_docks), 'bike_weight'] = ferry_crossing_points
gdf.loc[is_ferry & gdf['node_to_key'].isin(ferry_docks), 'bike_weight_rev'] = ferry_crossing_points

#road (non bike lane) multiplier. segments WITH a bike lane keep the default street weight for any direction the lane
#doesn't cover. segments with NO bike lane (BikeLane is blank) are checked, in this order:
#   NonPed 'V' (vehicle only)    -> impassable (infinite weight)
#   TrafDir 'P' (pedestrian only) -> ped_weight
#   anything else                -> default street weight (class IV)
no_bike_lane = gdf['BikeLane'].fillna('').astype(str).str.strip() == ''
non_ped = gdf['NonPed'].fillna('').astype(str).str.strip().str.upper()
traf_dir = gdf['TrafDir'].fillna('').astype(str).str.strip().str.upper()
gdf['road_mode'] = 'mixed_traffic'
gdf.loc[no_bike_lane & (traf_dir == 'P'), 'road_mode'] = 'ped_path'
gdf.loc[no_bike_lane & (non_ped == 'V'), 'road_mode'] = 'impassable'   #set last so it wins over 'P'
road_mode_multipliers = {'mixed_traffic': class_4_weight, 'ped_path': ped_weight, 'impassable': impassable_weight}
gdf['road_mult'] = gdf['road_mode'].map(road_mode_multipliers)
#ped-only paths get their own map class ('ped'); everything else off the bike network stays 'none' (Mixed Traffic)
gdf['road_facility'] = gdf['road_mode'].map({'ped_path': 'ped'}).fillna('none')
gdf['road_weight'] = gdf['length_ft'] * gdf['road_mult']
gdf.loc[gdf['road_mode'] == 'impassable', 'road_weight'] = impassable_weight   #(0 ft * inf would be NaN, not inf)
print("Road modes (segments):", gdf['road_mode'].value_counts().to_dict())

#BLANK SLATE: what each segment that has a bike lane would be without it, for the map page's "Ignore today's bike lanes" switch
#(citywide gaps). one letter per segment, exported as 'blank':
#   '.'      no bike lane today (or the ferry): nothing changes
#   f r b    a street: mixed traffic (class IV), only the way(s) its traffic goes (TrafDir), so a contraflow lane is gone.
#            forward (From -> To) / reverse / both
#   F R B    a path shared with walkers (ped_weight), which the page may suggest building on: a pedestrian path (TrafDir 'P') that
#            carries a lane, both ways; or a lane that is the only way through (NonPed 'V': bridge paths, the 1 Av tunnel), in the
#            lane's own direction(s), so the crossing stays open
#   x        can't be biked at all without its lane
#the page works the weights out itself (its own length x multiplier), so the letters only carry what it can't tell: the directions
def blank_letter(lane, traf_dir, non_ped, bike_dir, ferry):
    if not lane or ferry:
        return '.'
    if non_ped == 'V':
        return {'FT': 'F', 'TF': 'R', 'TW': 'B'}.get(bike_dir, 'x')
    if traf_dir == 'P':
        return 'B'
    return {'W': 'f', 'A': 'r', 'T': 'b'}.get(traf_dir, 'x')
segment_blank = {str(sid).strip(): blank_letter(lane, t, n, b, f) for sid, lane, t, n, b, f in
                 zip(gdf['SegmentID'], ~no_bike_lane, traf_dir, non_ped,
                     gdf['BIKE_TRAFDIR'].fillna('').astype(str).str.strip().str.upper(), is_ferry)}
print("Blank slate letters (segments):", pd.Series(list(segment_blank.values())).value_counts().to_dict())

#make graph with NetworkX
#MultiDiGraph, not DiGraph: a DiGraph keeps only ONE segment per direction between two nodes, so where segments run side
#by side (bike path next to its roadway) the last one read silently replaced the others. that cut the Williamsburg Bridge
#path off at Clinton St
G = nx.MultiDiGraph()

for idx, row in gdf.iterrows():
    u, v = row['node_from_key'], row['node_to_key']   #LION node ids, split where a crossing is disallowed (see above)
    
    #accounting for directionality

    bike_dir = str(row.get('BIKE_TRAFDIR') or '').strip().upper()
    road_dir = str(row.get('TrafDir') or '').strip().upper()
    
    base_attrs = {
        'length': row['length_ft'],
        'segment_id': row.get('SegmentID'),
        'geometry': row.geometry
    }

    #direction 1: forward (from -> to segments) 
    if bike_dir in ('FT', 'TW'):
        G.add_edge(u, v, reversed=False, streetname=row.get('Street'), weight=row['bike_weight'], facility=row.get('BikeLane'), mode='bike_network', **base_attrs)
    elif road_dir in ('W', 'T', 'P'):
        G.add_edge(u, v, reversed=False, streetname=row.get('Street'), weight=row['road_weight'], facility=row['road_facility'], mode=row['road_mode'], **base_attrs)

    #direction 2: reverse (to -> from segments) 
    if bike_dir in ('TF', 'TW'):
        G.add_edge(v, u, reversed=True, streetname=row.get('Street'), weight=row['bike_weight_rev'], facility=row.get('BikeLane'), mode='bike_network', **base_attrs)
    elif road_dir in ('A', 'T', 'P'):
        G.add_edge(v, u, reversed=True, streetname=row.get('Street'), weight=row['road_weight'], facility=row['road_facility'], mode=row['road_mode'], **base_attrs)

#apprx 183k linestrings
print(gdf.geom_type.value_counts())
print("Columns:", gdf.columns.tolist())
print(gdf.head(2).T)

#count nodes and edges
print(f"Nodes: {G.number_of_nodes()}, Directed Edges: {G.number_of_edges()}")

#check how many directed edges were created under each mode
from collections import Counter
modes = Counter(data['mode'] for _, _, data in G.edges(data=True))
print("Edge modes:", modes)


#print 5 sample bike_network edges and 5 mixed_traffic edges, and 5 sample protected bike network edges

print("--------STANDARD BIKE EDGES--------")

bike_edges = [(u, v, d) for u, v, d in G.edges(data=True) if d['mode'] == 'bike_network'][:5]
for u, v, d in bike_edges:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")

print("--------MIXED TRAFFIC EDGES--------")

mixed_traffic_edges = [(u, v, d) for u, v, d in G.edges(data=True) if d['mode'] == 'mixed_traffic'][:5]
for u, v, d in mixed_traffic_edges:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")

print("--------PED PATH EDGES (no bike lane)--------")

ped_path_edges = [(u, v, d) for u, v, d in G.edges(data=True) if d['mode'] == 'ped_path'][:5]
for u, v, d in ped_path_edges:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")

print("--------IMPASSABLE EDGES (vehicle only, no bike lane)--------")

impassable_edges = [(u, v, d) for u, v, d in G.edges(data=True) if d['mode'] == 'impassable'][:5]
for u, v, d in impassable_edges:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")

print("--------PROTECTED BIKE EDGES--------")

protected_bike_edges = [(u, v, d) for u, v, d in G.edges(data=True) if (d['mode'] == 'bike_network' and d['facility'] == ' 1')][:5]
for u, v, d in protected_bike_edges:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")

print("--------BOND ST EDGES--------")

bond_check = [(u, v, d) for u, v, d in G.edges(data=True) if ('BOND' in d['streetname'].upper())][:200]
for u, v, d in bond_check:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")

print("--------BIKE BLVD EDGES--------")

protected_bike_edges = [(u, v, d) for u, v, d in G.edges(data=True) if (d['mode'] == 'bike_network' and ((d['facility'] == ' 8') or (d['facility'] == '10')))]
for u, v, d in protected_bike_edges:
    print(f"{u} -> {v} | name: {repr(d['streetname'])} | facility: {repr(d['facility'])} | length: {d['length']:.1f} | weight: {d['weight']:.1f}")


#CREATE WEB VISUAL

#extract directed edges from NetworkX back into GeoDataFrame
edges_data = [
    {
        'u': u,
        'v': v,
        'reversed': d['reversed'],
        'segment_id': d.get('segment_id'),
        'streetname': d.get('streetname'),
        'weight': round(d['weight'], 1),
        'length': round(d['length'], 1),
        'mode': d['mode'],
        'facility': str(d['facility']).strip() if d['facility'] is not None else 'none',
        'geometry': d['geometry']
    }
    for u, v, d in G.edges(data=True)
]
edges_gdf = gpd.GeoDataFrame(edges_data, crs=gdf.crs)

#classify each physical segment as One-Way vs Two-Way in the graph
dir_counts = edges_gdf.groupby('segment_id')['u'].transform('count')
edges_gdf['flow_type'] = dir_counts.map({1: 'One-Way', 2: 'Two-Way'}).fillna('Other')

#restrict to local area (box) and reproject to WGS84 (EPSG:4326) for Leaflet/Folium
edges_wgs84 = edges_gdf.to_crs(epsg=4326)
bbox_edges = edges_wgs84.cx[-74.267937:-73.696085, 40.490691:40.920841].copy()

#collapse two-way segments into 1 line per physical street for fast rendering
#(stable sorts: ~1,900 LION SegmentIDs are listed twice, mostly one street under two names. always keep the first one listed,
#instead of whichever an unstable sort happens to put first, so a small change doesn't reshuffle names all over the map)
summary_edges = (
    bbox_edges.sort_values('reversed', kind='stable')
    .groupby('segment_id', as_index=False)
    .agg({
        'geometry': 'first',
        'flow_type': 'first',
        'streetname': 'first',
        'mode': lambda x: ' / '.join(dict.fromkeys(x)),
        'facility': lambda x: ' / '.join(dict.fromkeys(x)),
        'weight': lambda x: ' | '.join(map(str, x)),
        'reversed': 'first',
        'u': 'first',
        'v': 'first'
    })
)
summary_edges = gpd.GeoDataFrame(summary_edges, geometry='geometry', crs="EPSG:4326")

#remove edges without geometry
summary_edges = summary_edges[~summary_edges.geometry.is_empty].copy()

#simplify geometry slightly (0.00001 deg ≈ 1 meter) to shrink HTML size
summary_edges['geometry'] = summary_edges['geometry'].simplify(0.00001)

#simplify precision to reduce decimal counts
summary_edges['geometry'] = shapely.set_precision(summary_edges['geometry'], grid_size=0.00001)

def label_subclass(fac_str):
    #extract the primary bike facility code if present (ignore 'none' unless both directions are 'none')
    parts = [p.strip() for p in fac_str.split('/') if p.strip() != 'none'] #remove silly spacing
    code = parts[0] if parts else 'none'
    
    subclass_names = {
        '1': 'Class I (Protected)',
        '2': 'Class II (Painted Lane)',
        '3': 'Class III (Sharrow)',
        '4': 'Class II (Ped Bridge)',
        '5': 'Combo I + II',
        '6': 'Combo II + III',
        '8': 'Combo I + III',
        '9': 'Combo II + I',
        '10': 'Combo III + I',
        '11': 'Combo III + II',
        'ped': 'Ped-Only',
        'none': 'Mixed Traffic'
    }
    return subclass_names.get(code, f'Other ({code})')

summary_edges['subclass'] = summary_edges['facility'].apply(label_subclass)

#NOTE: PDK MAY NOT LIKE HEX CODES, TRY RGB IF HEX FAILS
# Assign distinct colors to each subclass present in the bounding box
subclass_palette = {
    'Class I (Protected)': [0, 109, 44],        # dark green
    'Combo I + II': [44, 162, 95],              # medium green
    'Combo II + I': [44, 162, 95],              # medium green
    'Combo I + III': [45, 132, 33],             # medium-dark green
    'Combo III + I': [45, 132, 33],             # medium-dark green
    'Class II (Painted Lane)': [0, 238, 95],    # light green
    'Class II (Ped Bridge)': [0, 238, 95],      # light green
    'Combo II + III': [111, 238, 161],          # sickly pale green
    'Combo III + II': [111, 238, 161],          # sickly pale green
    'Ped-Only': [166, 217, 106],    # light yellow-green (ped-only paths with no bike lane)
    'Class III (Sharrow)': [217, 95, 2],        # orange
    'Mixed Traffic': [150, 150, 150],           # gray
}

#build colors for summary edges, gray defaults
summary_edges['color'] = summary_edges['subclass'].map(subclass_palette).apply(
    lambda c: c if isinstance(c, list) else [100, 100, 100]
)

class_1_thickness = 35 #set anchor thickness to class I lanes

#create width map for each lane type
width_map = {
    'Class I (Protected)': class_1_thickness,     #thickest highlight for protected bike lanes
    'Combo I + II': class_1_thickness * 0.67,
    'Combo II + I': class_1_thickness * 0.67,
    'Combo I + III': class_1_thickness * 0.76,
    'Combo III + I': class_1_thickness * 0.76,
    'Class II (Painted Lane)': class_1_thickness * 0.43,
    'Class II (Ped Bridge)': class_1_thickness * 0.43,
    'Combo II + III': class_1_thickness * 0.33,
    'Combo III + II': class_1_thickness * 0.33,
    'Ped-Only': class_1_thickness * 0.38,   #weight 2.5 sits between class II (2) and combo II + III (3.5)
    'Class III (Sharrow)': class_1_thickness * 0.26,
    'Mixed Traffic': class_1_thickness * 0.15
}

#create width based on mapping above
summary_edges['width'] = summary_edges['subclass'].map(width_map).fillna(2)

#build path edges with restricted precision for PDK
decimal_count = 5
summary_edges['path'] = summary_edges.geometry.apply(
    lambda g: [[round(x, decimal_count), round(y, decimal_count)] for x, y in g.coords]
)

#extract midpoint & bearing angle for one-way directional arrows citywide
one_way = summary_edges[summary_edges['flow_type'] == 'One-Way'].copy()

def get_arrow_data(row):
    coords = row['path']
    if len(coords) < 2:
        return None
    if row['reversed']:
        coords = coords[::-1]
    mid_idx = len(coords) // 2
    mx, my = coords[mid_idx]
    lon1, lat1 = coords[0]
    lon2, lat2 = coords[-1]
    dx = (lon2 - lon1) * math.cos(math.radians(my))
    dy = lat2 - lat1
    #deck.gl TextLayer angle: counter-clockwise degrees from east
    angle = math.degrees(math.atan2(dy, dx))
    return {'pos': [mx, my], 'angle': round(angle, 1)}

arrow_records = [r for r in one_way.apply(get_arrow_data, axis=1) if r is not None]
arrows_df = pd.DataFrame(arrow_records)

#--------------------------------------------------------------------------
#INTERACTIVE WEIGHT-RADIUS MAP
#replaces the old pydeck output. Exports the routing graph for the map page in UrbanBlogs
#(posts/nyc_bike_expander.html), so pins, snapping, and the weight-radius search all run in the browser with no server.
#web_export packs it into a compact binary and draws it as vector tiles; the page's HTML/JS lives in UrbanBlogs.
#--------------------------------------------------------------------------

#draw thinner mixed-traffic streets underneath and thick protected lanes on top
summary_edges = summary_edges.sort_values('width', ascending=True, kind='stable').reset_index(drop=True)

#---- graph data for the browser ----
#every physical segment gets: node it starts at (NodeIDFrom), node it ends at (NodeIDTo), and the weight of travelling
#forward (From -> To, same direction the geometry is drawn) and in reverse (To -> From). null = not allowed that way.
fwd = bbox_edges[~bbox_edges['reversed']].drop_duplicates('segment_id').set_index('segment_id')
rev = bbox_edges[bbox_edges['reversed']].drop_duplicates('segment_id').set_index('segment_id')
seg_ids = summary_edges['segment_id']

node_from = seg_ids.map(fwd['u']).fillna(seg_ids.map(rev['v']))  #reverse edges were stored as (To, From), so swap back
node_to   = seg_ids.map(fwd['v']).fillna(seg_ids.map(rev['u']))
w_fwd = seg_ids.map(fwd['weight'])
w_rev = seg_ids.map(rev['weight'])

#node ids -> small integers so the browser can use typed arrays
n_seg = len(summary_edges)
node_codes, _ = pd.factorize(pd.concat([node_from, node_to], ignore_index=True))
nf_idx, nt_idx = node_codes[:n_seg], node_codes[n_seg:]

name_codes, name_labels = pd.factorize(summary_edges['streetname'].fillna('').astype(str))
sub_codes, sub_labels = pd.factorize(summary_edges['subclass'])

def nan_to_none(series):
    #null = can't travel that way: no edge that direction (NaN) or an impassable one (infinite weight)
    return [None if pd.isna(x) or not math.isfinite(x) else round(float(x), 1) for x in series]

#define legend items: (color, label, weight multiplier shown on the map legend). multipliers come from the same values the
#routing uses above, so the legend can't drift from the real weights
legend_items = [
    ("#006d2c", "Class I (Protected)", lane_class_multipliers[' 1']),
    ("#2d8421", "Combo I + III (Bike Boulevard)", lane_class_multipliers[' 8']),
    ("#2ca25f", "Combo I + II (Protected w/ Painted Sections)", lane_class_multipliers[' 5']),
    ("#00ee5f", "Class II (Painted / Ped Bridge)", lane_class_multipliers[' 2']),
    ("#a6d96a", "Ped-Only (no bike lane, shared with walkers)", ped_weight),
    ("#6feea1", "Combo II + III (Painted w/ Sharrow Sections)", lane_class_multipliers[' 6']),
    ("#d95f02", "Class III (Sharrow)", lane_class_multipliers[' 3']),
    ("#969696", "Mixed Traffic (Class IV)", class_4_weight),
]

export = {
    'multipliers': [class_1_weight, class_2_weight, class_3_weight, class_4_weight, ped_weight],  #[4] = ped-only paths (impassable is exported as null weights, not here)
    'subs': [str(s) for s in sub_labels],
    'sub_colors': [subclass_palette.get(s, [100, 100, 100]) for s in sub_labels],
    'sub_widths': [float(width_map.get(s, 2)) for s in sub_labels],
    'names': [str(s) for s in name_labels],
    'level': ''.join(segment_levels.get(str(s).strip(), '*') for s in seg_ids),  #one letter per segment, same order as the columns below
    'boro': ''.join(segment_boros.get(str(s).strip(), '0') for s in seg_ids),  #one digit per segment, same order
    'blank': ''.join(segment_blank.get(str(s).strip(), '.') for s in seg_ids),  #one letter per segment, same order: the segment without its bike lane (see BLANK SLATE above)
    'nf': [int(x) for x in nf_idx],
    'nt': [int(x) for x in nt_idx],
    'wf': nan_to_none(w_fwd),
    'wr': nan_to_none(w_rev),
    'name': [int(x) for x in name_codes],
    'sub': [int(x) for x in sub_codes],
    'coords': [[v for pt in p for v in pt] for p in summary_edges['path']],  #flat [lon,lat,lon,lat,...]
    'legend': [[hex_col, label, float(mult)] for hex_col, label, mult in legend_items],  #legend rows on the map page, in order: [color, label, multiplier]
}

#write the map data (packed network + vector tiles) into the UrbanBlogs checkout. the page itself
#(posts/nyc_bike_expander.html) lives in UrbanBlogs and is edited there; this only replaces src/bike_network/
out_dir = export_web(export, urbanblogs_dir, source=os.path.basename(args.gpkg))

#TEST ONLY (crossing review): write every listed crossing as a point the map page draws, with the streets at each level
import json
xing_pts = gpd.GeoSeries(gpd.points_from_xy([r['x'] for r in crossing_report], [r['y'] for r in crossing_report]),
                         crs=gdf.crs).to_crs(epsg=4326)
with open(os.path.join(out_dir, 'crossings_test.json'), 'w', encoding='utf-8') as f:
    json.dump([{'node': r['node'], 'kind': r['kind'], 'lon': round(pt.x, 6), 'lat': round(pt.y, 6),
                'levels': r['levels'], 'note': r.get('note', '')} for r, pt in zip(crossing_report, xing_pts)], f)
print(f"crossings: wrote {len(crossing_report)} review points to {os.path.join(out_dir, 'crossings_test.json')}")
