"""Conservative map candidates for separately verified training locations."""
from copy import deepcopy
import json
import re
from urllib.parse import urlencode, urlsplit

import combine
import run_pipeline
from scripts.admin.live_collect import stamp, url
from scripts.v2 import claim_gate, discovery, geocoding, pls

ROAD_TYPES = (
    r"Street|St|Road|Rd|Avenue|Ave|Drive|Dr|Court|Ct|Crescent|Cres|Circuit|Cct|"
    r"Terrace|Tce|Lane|Ln|Boulevard|Blvd|Parade|Pde|Place|Pl|Highway|Hwy|Way"
)
STREET = (
    r"[1-9]\d{0,4}[A-Za-z]? [A-Za-z][\w' -]{0,65}? "
    rf"(?:{ROAD_TYPES})(?: (?:North|South|East|West))?"
)
ROAD_CODES = {
    "street": "ST", "road": "RD", "avenue": "AVE", "drive": "DR", "court": "CT",
    "crescent": "CRES", "circuit": "CCT", "terrace": "TCE", "lane": "LN",
    "boulevard": "BLVD", "parade": "PDE", "place": "PL", "highway": "HWY", "way": "WAY",
}
LOCALITY = r"[A-Za-z][A-Za-z' -]{0,38}?"
MAX_LOCATION_BYTES = 200_000


def bound_address(name, evidence):
    """Read a named physical venue's address from its exact reviewed public excerpt."""
    if not isinstance(evidence, dict):
        return None
    source = url(evidence.get("sourceUrl"))
    quote = evidence.get("quote")
    if not source or not isinstance(quote, str) or len(quote) > 8000:
        return None
    visible = claim_gate._visible_text(quote.encode())
    escaped_name = re.escape(" ".join(name.split()))
    expression = (
        rf"(?<!\w){escaped_name}(?!\w)\s*(?:[:,—–-]\s*)?"
        rf"(?P<street>{STREET})\s*,\s*(?P<suburb>{LOCALITY})\s+(?:QLD|Queensland)\s+"
        r"(?P<postcode>4\d{3})(?!\w)"
    )
    matches = {tuple(match.group(key) for key in ("street", "suburb", "postcode"))
               for match in re.finditer(expression, visible, re.IGNORECASE)}
    if len(matches) != 1:
        return None
    street, suburb, postcode = matches.pop()
    return {"address": f"{street}, {suburb} QLD {postcode}", "street": street,
            "suburb": suburb, "postcode": postcode, "addressSourceUrl": source}


def public_json(collector, target):
    status, headers, body, final = collector.fetch(target, {urlsplit(target).hostname})
    if (status != 200 or final != target or len(body) > MAX_LOCATION_BYTES
            or headers.get("content-encoding", "identity").lower() != "identity"):
        raise ValueError("Official location data unavailable")
    obj = claim_gate.loads_json_no_duplicates(body)
    if not isinstance(obj, dict):
        raise ValueError("Invalid official location data")
    return obj


def approved_point(venue, baseline, address):
    expected = pls.normal(address)
    name = combine.norm(venue["name"])
    matches = [row for row in baseline.get("venues", [])
               if combine.norm(row["name"]) == name and pls.normal(row.get("address", "")) == expected]
    if len(matches) != 1:
        return None
    point = matches[0].get("coordinates")
    if (not point or point.get("ownerVerified") or point.get("verificationStatus") != "verified"
            or pls.normal(point.get("matchedAddress", "")) != expected):
        return None
    return deepcopy(point)


def school_point(venue, address, collector):
    # Use only the existing independently checked name, campus address and centre-code pairs.
    for short_name, (name, official_address, _, _, _) in run_pipeline.SCHOOLS.items():
        if (combine.norm(venue["name"]) not in {combine.norm(short_name), combine.norm(name)}
                or pls.normal(address) != pls.normal(official_address)):
            continue
        code = run_pipeline.SCHOOL_CODES.get(name)
        if not code:
            return None
        target = run_pipeline.school_query(code)
        obj = public_json(collector, target)
        sr = obj.get("spatialReference", {}).get("wkid")
        if sr != 4326 or obj.get("error") or obj.get("exceededTransferLimit"):
            raise ValueError("Official school point is missing an unambiguous WGS84 geometry")
        point = run_pipeline.official_school_coordinates(json.dumps(obj), name, code, target, address)
        if point is None or any(type(point[key]) not in (int, float) for key in ("longitude", "latitude")):
            return None
        point = {key: value for key, value in point.items() if key in combine.FIELDS["coordinates"].split()}
        point.update(sourceType="official_school_campus", licence="CC BY 4.0", licenceUrl=pls.LICENCE,
                     verificationStatus="verified", checkedAt=stamp())
        return point
    return None


def property_point(address, collector):
    # QSCF supplies a published geometry already transformed to EPSG:4326.
    # Use direct exact-address corroboration, never an unlabelled PLS raw point.
    record = {**address, "state": "QLD"}
    _, _, road_type, direction = pls.address_components(record)
    street = address["street"]
    full = f'{street} {address["suburb"]} QLD'
    suffix = f" {direction}" if direction else ""
    base = street.removesuffix(" " + street.split()[-1]) if direction else street
    base = base.rsplit(" ", 1)[0]
    forms = {full, f'{base} {road_type}{suffix} {address["suburb"]} QLD',
             f'{base} {ROAD_CODES[road_type]}{suffix} {address["suburb"]} QLD'}
    literals = ", ".join("'" + value.upper().replace("'", "''") + "'" for value in sorted(forms, key=str.casefold))
    query = urlencode({"where": f"UPPER(address) IN ({literals}) AND geocode_type='PC'",
                       "outFields": "address,address_pid,lotplan,geocode_type",
                       "outSR": 4326, "returnZ": "false", "f": "json"})
    target = pls.QSCF + "0/query?" + query
    row = pls.single(public_json(collector, target), 4326, "esriGeometryPoint")
    attrs = row["attributes"]
    if (attrs.get("geocode_type") != "PC" or pls.normal(attrs.get("address", "")) != pls.normal(full)
            or attrs.get("address_pid") in (None, "") or not re.fullmatch(r"[0-9]{1,5}[A-Z]{1,4}[0-9]{1,8}", attrs.get("lotplan", ""))):
        raise ValueError("Official property address or parcel does not match the verified address")
    lon, lat = pls.point(row["geometry"]["x"], row["geometry"]["y"])
    return {"longitude": lon, "latitude": lat, "source": "Queensland QSCF address data",
            "sourceType": "verified_open_geospatial_fallback", "sourceUrl": target, "precision": "property",
            "matchedAddress": address["address"], "verificationStatus": "verified", "checkedAt": stamp(),
            "featureId": str(attrs["address_pid"]), "lotPlan": attrs["lotplan"], "geocodeType": "PC",
            "coordinateMethod": "Exact corroborated physical address; QSCF EPSG:4326 property point",
            "attribution": pls.ATTRIBUTION, "licence": "CC BY 4.0", "licenceUrl": pls.LICENCE}


def resolve(venue, baseline, *, evidence=None, collector=None):
    """Render a gate-admitted venue, preserving verified addresses even without a point."""
    result = deepcopy(venue)
    address = bound_address(venue["name"], evidence)
    if not address:
        return result
    if result.get("address") and pls.normal(result["address"]) != pls.normal(address["address"]):
        # Different physical evidence needs identity review before replacing prior map data.
        return result
    result.update({key: address[key] for key in ("address", "suburb", "addressSourceUrl")})
    result.update(coordinates=None, geocodingStatus="coordinate_unresolved")
    try:
        point = approved_point(venue, baseline, address["address"])
        if not point and collector is not None:
            point = school_point(venue, address["address"], collector) or property_point(address, collector)
        if point:
            combine.check_coordinates(point)
            if any(not point.get(key) for key in ("source", "sourceType", "sourceUrl", "precision",
                                                  "attribution", "licence", "licenceUrl", "checkedAt")):
                raise ValueError("Verified point provenance incomplete")
            geocoding._coordinates(point["longitude"], point["latitude"])
            result.update(coordinates=point, geocodingStatus="matched")
    except (ValueError, KeyError, TypeError, OSError, discovery.SourceError, claim_gate.ClaimGateError):
        # Successful address corroboration is independent of unsupported or failed geocoding.
        pass
    return result
