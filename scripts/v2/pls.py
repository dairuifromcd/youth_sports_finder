"""Anonymous Queensland PLS with per-record QSCF identity and CRS verification.

PLS does not declare a datum. Never export its raw point directly: require a
same-address/parcel QSCF point in EPSG:7844 matching it, then use that official
point requested in EPSG:4326. Unknown datum/identity stays unresolved.
"""
import hashlib
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERSION = 'qld-pls-qscf-1'
ENDPOINT = 'https://information.qld.gov.au/service/land/property/ValidationService/PLSplusPublic/rest/ParseAddress'
QSCF = 'https://spatial-gis.information.qld.gov.au/arcgis/rest/services/PlanningCadastre/QSCF_LandParcelPropertyFramework/FeatureServer/'
SOURCE = 'https://www.data.qld.gov.au/dataset/property-location-service'
LICENCE = 'https://creativecommons.org/licenses/by/4.0/'
ATTRIBUTION = ('© State of Queensland (Department of Natural Resources and Mines, Manufacturing and Regional and Rural Development), '
               'Property Location Service / QSCF. CC BY 4.0. Property point; not a hall or entrance. '
               'Coordinates adapted from official QSCF address data for web map display.')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError('PLS/QSCF redirect rejected')


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def normal(value):
    value = str(value).lower().strip()
    aliases = {'rd': 'road', 'st': 'street', 'ave': 'avenue', 'av': 'avenue', 'dr': 'drive',
               'ct': 'court', 'cres': 'crescent', 'cct': 'circuit', 'tce': 'terrace', 'ln': 'lane',
               'blvd': 'boulevard', 'bvd': 'boulevard', 'pde': 'parade', 'pl': 'place', 'hwy': 'highway', 'qld': 'queensland', 'w': 'west', 'e': 'east', 'n': 'north', 's': 'south'}
    return ' '.join(aliases.get(t, t) for t in re.findall(r'[a-z0-9]+', value))


def address_components(record):
    """Only parse complete simple numbered physical addresses; unknown forms review."""
    tokens = normal(record['address']).split()
    tail = normal(record['suburb'] + ' ' + record['state'] + ' ' + record['postcode']).split()
    if tokens[-len(tail):] != tail:
        raise ValueError('PLS expected address components incomplete')
    street = tokens[:-len(tail)]
    if len(street) < 3 or not re.fullmatch(r'[0-9]+[a-z]?', street[0]):
        raise ValueError('PLS unsupported expected street number')
    suffix = street.pop() if street[-1] in ('north', 'south', 'east', 'west') else ''
    road_type = street.pop()
    if road_type not in {'street', 'road', 'avenue', 'drive', 'court', 'crescent', 'circuit',
                         'terrace', 'lane', 'boulevard', 'parade', 'place', 'highway', 'way'}:
        raise ValueError('PLS unsupported expected street type')
    return street[0], ' '.join(street[1:]), road_type, suffix


def point(lon, lat):
    # Numeric strings are part of the documented PLS schema; booleans are not.
    if isinstance(lon, bool) or isinstance(lat, bool):
        raise ValueError('Invalid PLS/QSCF coordinates')
    try:
        lon, lat = float(lon), float(lat)
    except (TypeError, ValueError):
        raise ValueError('Invalid PLS/QSCF coordinates') from None
    if not (math.isfinite(lon) and math.isfinite(lat) and 138 < lon < 154 and -29.2 < lat < -9):
        raise ValueError('Invalid PLS/QSCF coordinates')
    return lon, lat


def single(obj, sr, kind):
    rows = obj.get('features', [])
    if (obj.get('error') or obj.get('exceededTransferLimit') or len(rows) != 1 or
            obj.get('geometryType') != kind or obj.get('spatialReference', {}).get('wkid') != sr):
        raise ValueError('QSCF missing, ambiguous, truncated or incorrect CRS/geometry')
    return rows[0]


class PLS:
    def __init__(self, cache, offline=False, refresh=False):
        self.cache = Path(cache) / 'pls'
        self.cache.mkdir(parents=True, exist_ok=True)
        self.offline, self.refresh = offline, refresh
        self.last = 0
        self.manifest = []
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, endpoint, body=None):
        # Exact paths only; arbitrary hosts, credentials, ports and redirects rejected.
        p = urllib.parse.urlsplit(endpoint)
        qscf_allowed = any(endpoint.startswith(QSCF + layer + '/query?') for layer in ('0', '120'))
        if endpoint != ENDPOINT and not qscf_allowed:
            raise ValueError('PLS endpoint rejected')
        if p.scheme != 'https' or p.username or p.password or p.port is not None or p.fragment:
            raise ValueError('PLS endpoint rejected')
        identity = {'adapterVersion': VERSION, 'endpoint': endpoint, 'body': body}
        key = hashlib.sha256(canonical(identity).encode()).hexdigest()
        path = self.cache / (key + '.json')
        if path.exists() and not self.refresh:
            obj = json.loads(path.read_text())
            if obj.get('request') != identity or obj.get('sha256') != hashlib.sha256(canonical(obj.get('response')).encode()).hexdigest():
                raise ValueError('PLS cache identity/content mismatch')
            age = time.time() - datetime.fromisoformat(obj['checkedAt']).timestamp()
            if self.offline or 0 <= age < 7 * 86400:
                self.manifest.append({'url': endpoint, 'checkedAt': obj['checkedAt'], 'sha256': obj['sha256'], 'mode': 'offline' if self.offline else 'cache'})
                return obj
        if self.offline:
            raise ValueError('PLS offline cache miss')
        for attempt in range(3):
            time.sleep(max(0, 1 - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                req = urllib.request.Request(endpoint, data=canonical(body).encode() if body is not None else None,
                                             headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'YouthSportsFinder/2.0'})
                with self.opener.open(req, timeout=18) as response:
                    if response.geturl() != endpoint or response.status != 200:
                        raise ValueError('PLS API access failure')
                    raw = response.read(2000001)
                    if len(raw) > 2000000:
                        raise ValueError('PLS response size limit')
                    result = json.loads(raw)
                if not isinstance(result, dict):
                    raise ValueError('PLS invalid response')
                obj = {'request': identity, 'httpStatus': 200, 'checkedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                       'response': result, 'sha256': hashlib.sha256(canonical(result).encode()).hexdigest()}
                temp = path.with_suffix('.tmp')
                temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')
                temp.replace(path)
                self.manifest.append({'url': endpoint, 'checkedAt': obj['checkedAt'], 'sha256': obj['sha256'], 'mode': 'live'})
                return obj
            except Exception as exc:
                retry = isinstance(exc, (TimeoutError, urllib.error.URLError))
                if isinstance(exc, urllib.error.HTTPError):
                    retry = exc.code in (429, 500, 502, 503, 504)
                if not retry or attempt == 2:
                    error = {'request': identity, 'checkedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                             'reason': type(exc).__name__, 'httpStatus': getattr(exc, 'code', None)}
                    path.with_suffix('.error.json').write_text(json.dumps(error, indent=2) + '\n')
                    raise ValueError('PLS API access failure: ' + type(exc).__name__) from exc
                time.sleep(2 ** attempt)

    def query(self, layer, lotplan, sr):
        query = urllib.parse.urlencode({'where': "lotplan='" + lotplan + "'", 'outFields': '*', 'outSR': sr, 'returnZ': 'false', 'f': 'json'})
        return self.request(QSCF + str(layer) + '/query?' + query)

    def match(self, record):
        address = record['address']
        verification = record['plsVerification']
        lot, plan = verification['lot'], verification['plan']
        if not re.fullmatch(r'[0-9]{1,5}', lot) or not re.fullmatch(r'[A-Z]{1,4}[0-9]{1,8}', plan):
            raise ValueError('PLS verified Lot/Plan required')
        lotplan = lot + plan
        if record['state'] != 'QLD' or not re.fullmatch(r'4[0-9]{3}', record['postcode']):
            raise ValueError('PLS requires a Queensland postcode/state')
        expected = address_components(record)
        raw = self.request(ENDPOINT, {'ParseAddress': {'AddressString': address.replace(',', '')}})
        result = raw['response'].get('ParseAddressResponse', {}).get('ParseAddressResult', {})
        rows = result.get('Results', {}).get('Result', [])
        rows = [rows] if isinstance(rows, dict) else rows
        if str(result.get('ResultCount')) != '1' or not isinstance(rows, list) or len(rows) != 1:
            raise ValueError('PLS no unique exact address candidate')
        row = rows[0]
        a = row.get('Address', {})
        road = a.get('Road', {})
        number = a.get('RoadNumber', {})
        if (a.get('Unit') or a.get('Level') or number.get('Last') or number.get('SuffixLast')):
            raise ValueError('PLS unsupported subaddress/range')
        returned = ' '.join(str(v) for v in [str(number.get('First', '')) + str(number.get('SuffixFirst', '')),
                            road.get('Name', ''), road.get('TypeCode', ''), road.get('Suffix', ''),
                            a.get('Locality', ''), a.get('State', ''), a.get('Postcode', '')] if v)
        actual = (normal(str(number.get('First', '')) + str(number.get('SuffixFirst', ''))),
                  normal(road.get('Name', '')), normal(road.get('TypeCode', '')), normal(road.get('Suffix', '')))
        # Each component must agree separately; concatenated token equality alone
        # can hide a suffix/type shifted into the road-name field.
        if (actual != expected or normal(a.get('Locality', '')) != normal(record['suburb']) or normal(returned) != normal(address) or not number.get('First') or not road.get('Name') or
                not road.get('TypeCode') or a.get('State') != 'QLD' or str(a.get('Postcode')) != record['postcode'] or
                row.get('PhysicalAddressIndicator') != 'Y' or str(row.get('Confidence')) != '100'):
            raise ValueError('PLS address component/physical/confidence mismatch')
        if row.get('Parcel', {}) != {'Lot': lot, 'Plan': plan}:
            raise ValueError('PLS Lot/Plan identity mismatch')
        geo = row.get('Geocode', {})
        if geo.get('TypeCode') != 'PC':
            raise ValueError('PLS unsupported geocode type')
        original = point(geo.get('Longitude'), geo.get('Latitude'))
        q2020 = self.query(0, lotplan, 7844)
        qmap = self.query(0, lotplan, 4326)
        parcel = self.query(120, lotplan, 7844)
        rows = [single(q2020['response'], 7844, 'esriGeometryPoint'), single(qmap['response'], 4326, 'esriGeometryPoint')]
        points = []
        for q in rows:
            attrs = q['attributes']
            if (attrs.get('lotplan') != lotplan or attrs.get('geocode_type') != 'PC' or
                    normal(attrs.get('address', '')) != normal(re.sub(r'\s+4[0-9]{3}$', '', address))):
                raise ValueError('QSCF address/Lot/Plan identity mismatch')
            points.append(point(q['geometry'].get('x'), q['geometry'].get('y')))
        if any(abs(a-b) > 0.000000011 for a,b in zip(original, points[0])):
            raise ValueError('PLS CRS unresolved: raw point does not match QSCF EPSG:7844')
        if rows[0]['attributes']['address_pid'] != rows[1]['attributes']['address_pid']:
            raise ValueError('QSCF transformed address identity mismatch')
        boundary = single(parcel['response'], 7844, 'esriGeometryPolygon')
        if boundary['attributes'].get('lotplan') != lotplan:
            raise ValueError('QSCF parcel identity mismatch')
        rings = boundary['geometry'].get('rings', [])
        if len(rings) != 1:
            raise ValueError('QSCF property holes/multiple rings require review')
        # Reuse existing simple-ring validation; it does not supply the map point.
        from geocoding import polygon_centroid, _on_segment
        polygon_centroid([{'lon': p[0], 'lat': p[1]} for p in rings[0]])
        inside = False
        for a,b in zip(rings[0], rings[0][1:]):
            if _on_segment(a,b,original):
                raise ValueError('PLS point on parcel boundary')
            if (a[1] > original[1]) != (b[1] > original[1]) and original[0] < a[0] + (original[1]-a[1])*(b[0]-a[0])/(b[1]-a[1]):
                inside = not inside
        if not inside:
            raise ValueError('PLS point outside verified property')
        return {'longitude': points[1][0], 'latitude': points[1][1], 'source': 'Queensland PLS',
                'sourceType': 'queensland_pls', 'precision': 'property', 'sourceUrl': SOURCE,
                'matchedAddress': address, 'lotPlan': lotplan, 'geocodeType': 'PC', 'matchConfidence': 100,
                'verificationStatus': 'verified', 'checkedAt': min(x['checkedAt'] for x in (raw,q2020,qmap,parcel)),
                'licence': 'CC BY 4.0', 'licenceUrl': LICENCE, 'attribution': ATTRIBUTION,
                'coordinateMethod': 'qscf_wgs84_point_after_pls_property_verification',
                'crsProvenance': {'plsDeclaredCrs': None, 'verifiedRawCrs': 'EPSG:7844', 'outputCrs': 'EPSG:4326',
                                  'method': 'Per-record PLS raw coordinates agree with QSCF EPSG:7844 within 1.1e-8 degrees; use same address_pid QSCF geometry requested in EPSG:4326. No global PLS datum assumption.',
                                  'originalCoordinates': list(original), 'qscfAddressId': rows[0]['attributes']['address_pid'],
                                  'verificationSources': [x['request']['endpoint'] for x in (q2020,qmap,parcel)]}}
