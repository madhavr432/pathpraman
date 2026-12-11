"""Pure-Python WGS84 Lon/Lat to UTM Easting/Northing projection (Karney/Kruger series).

Uses exact WGS84 ellipsoid constants and 6th-order Kruger n-series formulas to match
EPSG:32601..32660 (North) and EPSG:32701..32760 (South) to sub-millimeter precision
without requiring native pyproj/PROJ network bindings.
"""
import math

WGS84_A = 6378137.0
WGS84_F = 1.0 / 298.257223563
UTM_K0 = 0.9996
UTM_FALSE_EASTING = 500000.0
UTM_FALSE_NORTHING_SOUTH = 10000000.0

_N = WGS84_F / (2.0 - WGS84_F)
_N2 = _N * _N
_N3 = _N2 * _N
_N4 = _N3 * _N
_N5 = _N4 * _N
_N6 = _N5 * _N

_ECC = math.sqrt(WGS84_F * (2.0 - WGS84_F))
_RECTIFYING_A = (WGS84_A / (1.0 + _N)) * (1.0 + _N2 / 4.0 + _N4 / 64.0 + _N6 / 256.0)
_ALPHA = (
    0.5 * _N - (2.0 / 3.0) * _N2 + (5.0 / 16.0) * _N3 + (41.0 / 180.0) * _N4 - (127.0 / 288.0) * _N5 + (7891.0 / 37800.0) * _N6,
    (13.0 / 48.0) * _N2 - (3.0 / 5.0) * _N3 + (557.0 / 1440.0) * _N4 + (281.0 / 630.0) * _N5 - (1983433.0 / 1935360.0) * _N6,
    (61.0 / 240.0) * _N3 - (103.0 / 140.0) * _N4 + (15061.0 / 26880.0) * _N5 + (167603.0 / 181440.0) * _N6,
    (49561.0 / 161280.0) * _N4 - (179.0 / 168.0) * _N5 + (6601661.0 / 7257600.0) * _N6,
    (34729.0 / 80640.0) * _N5 - (3418889.0 / 1995840.0) * _N6,
    (212378941.0 / 319334400.0) * _N6,
)


def _is_finite_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _parse_utm_epsg(epsg: object) -> tuple[int, float]:
    if not isinstance(epsg, int) or isinstance(epsg, bool):
        raise ValueError(f"Unsupported UTM EPSG code: {epsg!r}")
    if 32601 <= epsg <= 32660:
        return epsg - 32600, 0.0
    if 32701 <= epsg <= 32760:
        return epsg - 32700, UTM_FALSE_NORTHING_SOUTH
    raise ValueError(f"Unsupported UTM EPSG code: {epsg!r}")


def lonlat_to_utm(lon: float, lat: float, epsg: int) -> tuple[float, float]:
    """Project WGS84 (lon, lat) in degrees to UTM (easting, northing) in metres for a standard UTM EPSG."""
    if not _is_finite_number(lon) or not _is_finite_number(lat):
        raise ValueError("Longitude and latitude must be finite numbers")
    lon_f = float(lon)
    lat_f = float(lat)
    if not (-180.0 <= lon_f <= 180.0 and -90.0 <= lat_f <= 90.0):
        raise ValueError("Longitude/latitude out of WGS84 bounds")

    zone, false_northing = _parse_utm_epsg(epsg)
    lon0 = 6.0 * zone - 183.0

    if abs(lat_f) == 90.0:
        return (
            UTM_FALSE_EASTING,
            false_northing + UTM_K0 * _RECTIFYING_A * math.copysign(math.pi / 2.0, lat_f),
        )

    phi = math.radians(lat_f)
    dlon = math.radians(((lon_f - lon0 + 180.0) % 360.0) - 180.0)

    tau = math.tan(phi)
    sigma = math.sinh(_ECC * math.atanh(_ECC * tau / math.hypot(1.0, tau)))
    tau_p = tau * math.hypot(1.0, sigma) - sigma * math.hypot(1.0, tau)

    cos_dl = math.cos(dlon)
    sin_dl = math.sin(dlon)
    denom = math.hypot(tau_p, cos_dl)
    if denom == 0.0:
        raise ValueError("Coordinate lies on Transverse Mercator singularity")

    xi_p = math.atan2(tau_p, cos_dl)
    eta_p = math.asinh(sin_dl / denom)

    xi = xi_p
    eta = eta_p
    for j, alpha_j in enumerate(_ALPHA, start=1):
        two_j = 2 * j
        xi += alpha_j * math.sin(two_j * xi_p) * math.cosh(two_j * eta_p)
        eta += alpha_j * math.cos(two_j * xi_p) * math.sinh(two_j * eta_p)

    easting = UTM_FALSE_EASTING + UTM_K0 * _RECTIFYING_A * eta
    northing = false_northing + UTM_K0 * _RECTIFYING_A * xi
    if not (math.isfinite(easting) and math.isfinite(northing)):
        raise ValueError("Non-finite UTM projection output")
    return easting, northing
