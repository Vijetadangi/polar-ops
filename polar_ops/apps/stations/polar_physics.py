"""
Astronomical Solar Daylight & Wind-Chill EVA Readiness calculations
for Indian Antarctic Research Stations (Maitri & Bharati).
"""

import math
from django.utils import timezone


def compute_polar_daylight(latitude_deg: float, dt=None) -> dict:
    """
    Compute solar declination and polar daylight regime for a given latitude and date.
    Returns solar elevation bounds, regime label, and estimated solar PV factor.
    """
    now = dt or timezone.now()
    day_of_year = now.timetuple().tm_yday

    # Solar declination approximation (degrees)
    declination = 23.44 * math.sin(math.radians((360.0 / 365.0) * (day_of_year - 81)))
    lat = latitude_deg

    # Max and min solar elevation at solar noon and solar midnight
    max_elev = 90.0 - abs(lat - declination)
    min_elev = -90.0 + abs(lat + declination) if (lat * declination) > 0 else -(90.0 - abs(lat - declination))
    # Exact solar midnight altitude: sin(h) = sin(lat)*sin(dec) - cos(lat)*cos(dec)
    lat_r = math.radians(lat)
    dec_r = math.radians(declination)
    sin_noon = max(-1.0, min(1.0, math.sin(lat_r) * math.sin(dec_r) + math.cos(lat_r) * math.cos(dec_r)))
    sin_midnight = max(-1.0, min(1.0, math.sin(lat_r) * math.sin(dec_r) - math.cos(lat_r) * math.cos(dec_r)))
    noon_elev = math.degrees(math.asin(sin_noon))
    midnight_elev = math.degrees(math.asin(sin_midnight))

    if midnight_elev > 0:
        regime = "Midnight Sun (24h Daylight)"
        pv_pct = 92
    elif noon_elev > 0:
        # Estimate daylight fraction via hour angle
        cos_h0 = -math.tan(lat_r) * math.tan(dec_r)
        cos_h0 = max(-1.0, min(1.0, cos_h0))
        daylight_hours = (2.0 * math.degrees(math.acos(cos_h0))) / 15.0
        regime = f"Day/Night Cycle (~{daylight_hours:.1f}h Sun)"
        pv_pct = min(85, max(15, int((daylight_hours / 24.0) * 100)))
    elif noon_elev > -6.0:
        regime = "Civil Polar Twilight"
        pv_pct = 8
    else:
        regime = "Polar Night (24h Darkness)"
        pv_pct = 0

    return {
        "declination_deg": round(declination, 1),
        "noon_elevation_deg": round(noon_elev, 1),
        "midnight_elevation_deg": round(midnight_elev, 1),
        "regime": regime,
        "solar_pv_pct": pv_pct,
    }


def compute_wind_chill(temp_c: float | None, wind_kmh: float | None) -> dict:
    """
    Compute North American/NWS Wind-Chill index (valid for T <= 10°C and V > 4.8 km/h)
    and classify outdoor EVA frostbite risk.
    """
    if temp_c is None or wind_kmh is None:
        return {
            "wind_chill_c": None,
            "eva_status": "UNAVAILABLE",
            "badge_class": "badge-neutral",
            "advisory": "Requires Ambient Temperature and Wind Speed readings.",
        }

    if temp_c <= 10.0 and wind_kmh > 4.8:
        v_pow = wind_kmh ** 0.16
        twc = 13.12 + 0.6215 * temp_c - 11.37 * v_pow + 0.3965 * temp_c * v_pow
    else:
        twc = temp_c

    twc_rounded = round(twc, 1)
    if twc_rounded <= -45.0:
        eva_status = "EXTREME FROSTBITE RISK"
        badge_class = "badge-danger"
        advisory = "Restrict outdoor movement; exposed skin freezes in < 5 minutes."
    elif twc_rounded <= -28.0:
        eva_status = "HIGH CAUTION (EVA)"
        badge_class = "badge-warn"
        advisory = "Mandatory extreme-cold gear, buddy check, and VHF check-ins."
    else:
        eva_status = "NOMINAL POLAR EVA"
        badge_class = "badge-ok"
        advisory = "Standard Antarctic protective gear required for outdoor tasks."

    return {
        "wind_chill_c": twc_rounded,
        "eva_status": eva_status,
        "badge_class": badge_class,
        "advisory": advisory,
    }
