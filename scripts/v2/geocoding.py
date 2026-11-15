"""Verified address resolution followed by offline G-NAF and official points.

Venue-specific names, address corrections and source selections belong in the
versioned verification records, never in this matcher. Raw source bodies and
their cache remain private; no coordinates are embedded in verification records.
"""
import json
import math
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlsplit


def normalize(value):
    value = unescape(str(value)).replace('\u200b', '').replace('\xa0', ' ').lower()
    value = re.sub(r'\b(rd|st|qld)\b', lambda m: {'rd': 'road', 'st': 'street', 'qld': 'queensland'}[m[1]], value)
    return re.sub(r'[^a-z0-9]+', ' ', value).strip()


class _VisibleText(HTMLParser):
    def __init__(self, value):
        super().__init__()
        self.parts, self.skip = [], 0
        self.feed(value)

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.skip += 1
        self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.skip = max(0, self.skip - 1)
        self.parts.append(' ')

    def handle_data(self, value):
        if not self.skip:
            self.parts.append(value)


def _text(value):
    return normalize(' '.join(_VisibleText(value).parts))


def _contains(text, term):
    return bool(normalize(term)) and (' ' + normalize(term) + ' ') in (' ' + text + ' ')


def _url(value):
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Verified coordinate sources require an HTTPS source URL')
    if parsed.hostname in ('maps.google.com', 'maps.google.com.au') or parsed.hostname.endswith('.google.com'):
        raise ValueError('Restricted map-service coordinates are not accepted')
    return value


def _source(fetch, url, digest=None):
    result = fetch.get(_url(url))
    if result.get('url') != url or not result.get('checkedAt') or not result.get('sha256'):
        raise ValueError('Source identity or collection metadata missing')
    if digest and result['sha256'] != digest:
        raise ValueError('Verified source content changed; address/location review required: ' + url)
    return result


def _coordinates(lon, lat):
    if (isinstance(lon, bool) or isinstance(lat, bool) or
            not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)) or
            not math.isfinite(lon) or not math.isfinite(lat) or
            not (138 < lon < 154 and -29.2 < lat < -9)):
        raise ValueError('Coordinate is not a finite Queensland point')
    return lon, lat


def _json(source):
    raw = source['html'].strip()
    if raw.startswith('<pre>') and raw.endswith('</pre>'):
        raw = unescape(raw[5:-6])
    return json.loads(raw)


def official_point(source, record):
    """Read one exact-identity ArcGIS point, never a viewport or centroid."""
    obj = _json(source)
    if obj.get('error') or obj.get('exceededTransferLimit'):
        raise ValueError('Coordinate service returned an error or truncated result')
    rows = obj.get('features', [])
    if len(rows) != 1:
        raise ValueError('Coordinate identity is missing or ambiguous')
    row = rows[0]
    attrs, geometry = row.get('attributes', {}), row.get('geometry', {})
    if record['sourceType'] == 'official_school_campus':
        if (str(attrs.get('centre_code', '')) != str(record['centreCode']) or
                normalize(attrs.get('centre_name', '')) not in {normalize(n) for n in record['apiNames']}):
            raise ValueError('School centre code/name or campus identity mismatch')
    else:
        selectors = record.get('identityFields', {})
        if not selectors or any(normalize(attrs.get(key, '')) not in {normalize(v) for v in values}
                                for key, values in selectors.items()):
            raise ValueError('Sports venue coordinate identity mismatch')
    lon, lat = _coordinates(geometry.get('x'), geometry.get('y'))
    sr = geometry.get('spatialReference', obj.get('spatialReference', {}))
    if sr and sr.get('wkid') != 4326 and sr.get('latestWkid') != 4326:
        raise ValueError('Coordinate service is not WGS84')
    return lon, lat, attrs


def _cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p):
    return (abs(_cross(a, b, p)) <= 1e-14 and
            min(a[0], b[0]) - 1e-12 <= p[0] <= max(a[0], b[0]) + 1e-12 and
            min(a[1], b[1]) - 1e-12 <= p[1] <= max(a[1], b[1]) + 1e-12)


def _intersects(a, b, c, d):
    if (_on_segment(a, b, c) or _on_segment(a, b, d) or
            _on_segment(c, d, a) or _on_segment(c, d, b)):
        return True
    return ((_cross(a, b, c) > 0) != (_cross(a, b, d) > 0) and
            (_cross(c, d, a) > 0) != (_cross(c, d, b) > 0))


def polygon_centroid(geometry):
    """Area centroid of a validated small closed ring, never a bbox centre.

    Computation uses the actual exterior ring in a local affine plane. This is
    an approximate property-level point, not a surveyed building/entrance point.
    Unsupported rings, holes and exterior centroids require further review.
    """
    if not isinstance(geometry, list) or not 4 <= len(geometry) <= 2000:
        raise ValueError('Property geometry must be one bounded closed ring')
    points = [_coordinates(p.get('lon'), p.get('lat')) for p in geometry if isinstance(p, dict)]
    if len(points) != len(geometry) or points[0] != points[-1] or len(set(points[:-1])) != len(points) - 1:
        raise ValueError('Property geometry is unclosed or repeats vertices')
    size = len(points) - 1
    for i in range(size):
        for j in range(i + 1, size):
            if j == i + 1 or (i == 0 and j == size - 1):
                continue
            if _intersects(points[i], points[i + 1], points[j], points[j + 1]):
                raise ValueError('Property geometry self-intersects or touches itself')
    # Translate before shoelace sums to avoid cancellation of large coordinates.
    origin = points[0]
    local = [(p[0] - origin[0], p[1] - origin[1]) for p in points]
    twice_area = cx = cy = 0.0
    for a, b in zip(local, local[1:]):
        cross = a[0] * b[1] - b[0] * a[1]
        twice_area += cross
        cx += (a[0] + b[0]) * cross
        cy += (a[1] + b[1]) * cross
    if abs(twice_area) <= 1e-14:
        raise ValueError('Property geometry has degenerate area')
    centroid = (origin[0] + cx / (3 * twice_area), origin[1] + cy / (3 * twice_area))
    inside = False
    for a, b in zip(points, points[1:]):
        if _on_segment(a, b, centroid):
            raise ValueError('Property centroid lies on boundary; further review required')
        if (a[1] > centroid[1]) != (b[1] > centroid[1]):
            crossing = a[0] + (centroid[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1])
            if centroid[0] < crossing:
                inside = not inside
    if not inside:
        raise ValueError('Property centroid lies outside the property ring')
    return _coordinates(*centroid)


def official_polygon(source, record):
    """Derive an explicitly approximate property point from one official ring."""
    if record.get('sourceType') != 'verified_open_geospatial_fallback' or record.get('precision') != 'property':
        raise ValueError('Derived polygon point must be labelled open geospatial property fallback')
    obj = _json(source)
    rows = obj.get('features', [])
    if obj.get('error') or obj.get('exceededTransferLimit') or len(rows) != 1:
        raise ValueError('Official property polygon is missing, ambiguous or incomplete')
    if obj.get('geometryType') != 'esriGeometryPolygon':
        raise ValueError('Official property geometry is not an explicit polygon')
    row = rows[0]
    attrs, geometry = row.get('attributes', {}), row.get('geometry', {})
    selectors = record.get('identityFields', {})
    if (not selectors.get('pfi') or not attrs.get('pfi') or
            any(normalize(attrs.get(key, '')) not in {normalize(v) for v in values}
                for key, values in selectors.items())):
        raise ValueError('Official property polygon name/type/stable identity mismatch')
    sr = geometry.get('spatialReference', obj.get('spatialReference', {}))
    if sr.get('wkid') != 4326 and sr.get('latestWkid') != 4326:
        raise ValueError('Official property polygon is not WGS84')
    rings = geometry.get('rings', [])
    if not isinstance(rings, list) or len(rings) != 1:
        raise ValueError('Official property polygon holes/multiple rings require review')
    if any(not isinstance(point, (list, tuple)) or len(point) != 2 for point in rings[0]):
        raise ValueError('Official property polygon requires 2D coordinate pairs')
    lon, lat = polygon_centroid([{'lon': p[0], 'lat': p[1]} for p in rings[0]])
    return lon, lat, {**attrs, 'featureId': str(attrs['pfi']), 'coordinateMethod': 'verified_polygon_centroid'}


def resolve(venue, raw_addresses, fetch, geocoder, records, pls=None):
    """Resolve a confirmed venue in-place; failures never retain an old point.

    The caller controls training eligibility, catches errors into its review
    queue and exports minimized provenance. Records are reviewed address/source
    facts; a successful fetch alone does not establish venue identity.
    """
    venue['coordinates'] = None
    venue['geocodingStatus'] = 'address_unresolved'
    matches = [r for r in records if r.get('venueId') == venue['id']]
    if len(matches) != 1:
        raise ValueError('A unique verified address record is required')
    record = matches[0]
    if record.get('version') != 1 or normalize(record.get('venueName', '')) != normalize(venue['name']):
        raise ValueError('Address verification version or venue identity mismatch')
    required = ('address', 'suburb', 'state', 'postcode', 'addressUrl', 'addressSha256',
                'identityTerms', 'resolutionReason')
    if any(not record.get(k) for k in required) or record['state'] != 'QLD':
        raise ValueError('Verified physical address or identity metadata incomplete')
    address = record['address']
    numbered = bool(re.match(r'^\d', address))
    unnumbered_campus = not numbered and record.get('sourceType') == 'official_school_campus'
    if (not numbered and not unnumbered_campus) or not re.fullmatch(r'4\d{3}', str(record['postcode'])):
        raise ValueError('Verified address requires a physical street number and Queensland postcode')
    if unnumbered_campus and (not re.search(r'\b(road|street|avenue|drive|lane|way|crescent|parade|circuit|terrace|court)\b', normalize(address))
                              or re.search(r'\b(po box|post office|postal)\b', normalize(address))):
        raise ValueError('Unnumbered campus fallback still requires an official physical street address')
    for part in (record['suburb'], record['state'], str(record['postcode'])):
        if not _contains(normalize(address), part):
            raise ValueError('Verified address components conflict')
    accepted = {normalize(address)} | {normalize(a) for a in record.get('acceptedRawAddresses', [])}
    if not raw_addresses or any(normalize(raw) not in accepted for raw in raw_addresses):
        raise ValueError('Unreviewed training address conflict or ambiguity')
    contact = _source(fetch, record['addressUrl'], record['addressSha256'])
    text = _text(contact['html'])
    parts = record.get('addressParts', [address])
    if (not parts or any(not _contains(text, term) for term in [*record['identityTerms'], *parts])):
        raise ValueError('Official page no longer corroborates venue/campus physical address')
    supporting = []
    for support in record.get('supportingSources', []):
        if not support.get('sha256') or not support.get('terms'):
            raise ValueError('Supporting address evidence requires a source hash and visible terms')
        checked = _source(fetch, support['url'], support['sha256'])
        if any(not _contains(_text(checked['html']), term) for term in support['terms']):
            raise ValueError('Supporting source no longer corroborates campus or address identity')
        supporting.append({'sourceUrl': support['url'], 'contentHash': checked['sha256'],
                           'checkedAt': checked['checkedAt']})
    resolution = {
        'rawAddresses': sorted(set(raw_addresses)), 'resolvedAddress': address,
        'sourceUrl': record['addressUrl'], 'checkedAt': contact['checkedAt'],
        'contentHash': contact['sha256'], 'basis': record['resolutionReason'],
        'verificationStatus': 'verified',
    }
    if supporting:
        resolution['supportingSources'] = supporting
    venue.update(address=address, suburb=record['suburb'], addressSourceUrl=record['addressUrl'],
                 addressResolution=resolution, geocodingStatus='coordinate_unresolved')
    point, gnaf_status = (None, 'incomplete_address') if unnumbered_campus else geocoder.match(address)
    venue['gnafStatus'] = gnaf_status
    if gnaf_status == 'ambiguous':
        venue['geocodingStatus'] = 'ambiguous'
        raise ValueError('G-NAF address has multiple point candidates; fallback rejected')
    if point:
        _coordinates(point.get('longitude'), point.get('latitude'))
        if point.get('source') != 'G-NAF' or not point.get('gnafPid') or not point.get('release'):
            raise ValueError('G-NAF point is missing PID/release provenance')
        _url(point['sourceUrl'])
        point.update(sourceType='gnaf_property', precision='property', matchedAddress=address,
                     verificationStatus='verified', checkedAt=contact['checkedAt'],
                     attribution=point.get('attribution', 'Geoscape Australia G-NAF; see source for release and licence'),
                     licence=point.get('licence', 'G-NAF licence; see source URL'))
        venue.update(coordinates=point, geocodingStatus='matched_gnaf')
        return resolution
    if not record.get('coordinateUrl') and record.get('plsVerification') and pls is not None:
        venue.update(coordinates=pls.match(record), geocodingStatus='matched_queensland_pls')
        return resolution
    if not record.get('coordinateUrl') and record.get('coordinateUnavailableReason'):
        venue['geocodingNote'] = record['coordinateUnavailableReason']
        return resolution
    source_type = record.get('sourceType')
    precision = {'official_school_campus': 'school_campus', 'official_sports_venue': 'sports_venue',
                 'verified_open_geospatial_fallback': 'property'}.get(source_type)
    if not precision or record.get('precision') != precision:
        raise ValueError('Coordinate source/precision classification is invalid')
    if any(not record.get(k) for k in ('coordinateUrl', 'source', 'attribution', 'licence', 'licenceUrl')):
        raise ValueError('Coordinate provenance or licence incomplete')
    _url(record['licenceUrl'])
    source = _source(fetch, record['coordinateUrl'], record.get('coordinateSha256'))
    coordinate_format = record.get('coordinateFormat', 'arcgis')
    if coordinate_format == 'arcgis_polygon':
        lon, lat, attrs = official_polygon(source, record)
    elif coordinate_format == 'arcgis':
        lon, lat, attrs = official_point(source, record)
    else:
        raise ValueError('Unsupported raw coordinate source format')
    point = {
        'longitude': lon, 'latitude': lat, 'source': record['source'], 'sourceType': source_type,
        'sourceUrl': record['coordinateUrl'], 'precision': precision, 'matchedAddress': address,
        'verificationStatus': 'verified', 'checkedAt': source['checkedAt'],
        'attribution': record['attribution'], 'licence': record['licence'], 'licenceUrl': record['licenceUrl'],
        'dataCurrency': attrs.get('data_currency') or record.get('dataRelease') or source['checkedAt'],
    }
    if source_type == 'official_school_campus':
        point['centreCode'] = str(record['centreCode'])
    if record.get('campus'):
        point['campus'] = record['campus']
    if attrs.get('disclaimer'):
        point['disclaimer'] = attrs['disclaimer']
    for key in ('featureId', 'coordinateMethod'):
        if key in attrs:
            point[key] = attrs[key]
    venue.update(coordinates=point, geocodingStatus='matched_' + source_type)
    return resolution
