"""Body composition algorithms for EufyLife smart scales.

Implements:
- Official Eufy/Holtek BhTwoLegs140 algorithm (impedance decode + 13 metrics)
- Smooth Official algorithm (removes weight/height step discontinuities)
- Tanita foot-to-foot 50 kHz equations (Jebb et al., 2000; Siri & Brozek)
- Hsieh et al. (2011) Asian foot-to-foot DXA-calibrated equation
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .const import (
    ALGO_HSIEH_2011,
    ALGO_OFFICIAL,
    ALGO_OFFICIAL_SMOOTH,
    ALGO_TANITA_BROZEK,
    ALGO_TANITA_SIRI,
)


def decode_impedance(enc: int | float | str | None) -> int | None:
    """Decode Eufy/BestHealth 24-bit obfuscated impedance into ohms.

    Returns None when the measurement has no valid impedance (e.g. weight-only).
    """
    if enc is None:
        return None
    try:
        raw = int(float(enc))
    except (TypeError, ValueError):
        return None
    if raw <= 0:
        return None
    if (raw & 0xFFFFFF) == 0xFFFFFF:
        return None
    # If already a plain ohm value (small integer in valid human range), accept it
    if 200 <= raw <= 1500:
        return raw

    w9 = (raw >> 12) & 0xF
    w10 = (raw & 0xF00) | ((raw >> 16) & 0xFF)
    w11 = (raw & 0xFF) << 2
    diff = w10 - (w11 + w9)
    # C signed division by 2 (truncate towards zero)
    z = int(diff / 2) & 0xFFFF
    if 200 <= z <= 1200:
        return z
    return None


def calc_age_from_birthday(
    birthday_ts: int | float | None, ref_time: datetime | None = None
) -> int | None:
    """Compute age in years matching EufyLife App convention (year difference)."""
    if not birthday_ts:
        return None
    try:
        bday = datetime.fromtimestamp(float(birthday_ts))
    except (TypeError, ValueError, OSError):
        return None
    ref = ref_time or datetime.now()
    age = ref.year - bday.year
    if age < 1 or age > 120:
        return None
    return age


def calc_bh140_full(
    weight_kg: float,
    height_cm: float,
    age: int,
    is_male: bool,
    imp_enc: int | float | str | None,
    *,
    is_athlete: bool = False,
    smooth: bool = False,
    z_offset: float = 0.0,
) -> dict[str, Any]:
    """Compute full body composition using the BhTwoLegs140 algorithm.

    When ``smooth=True``, removes the hard weight/height step multipliers
    (male <61.0 kg * 0.98; female <50 kg * 1.02, >60 kg * 0.96, >160 cm * 1.03).
    """
    result: dict[str, Any] = {}
    if weight_kg is None or weight_kg <= 0:
        return result

    w13 = int(round(weight_kg * 10.0))
    result["weight"] = round(w13 / 10.0, 2)

    h = int(round(height_cm)) if height_cm and height_cm > 0 else 0
    if h >= 50:
        h2 = h * h
        bmi_x10 = (w13 * 10000) // h2
        result["bmi"] = round(bmi_x10 / 10.0, 1)
    else:
        return result

    z_raw = decode_impedance(imp_enc)
    if z_raw is None:
        return result

    result["impedance"] = z_raw
    z = max(100.0, float(z_raw) + float(z_offset))

    # Validate Bh140 input ranges (weight 10..200kg, height 90..220cm, age 6..99)
    if not (100 <= w13 <= 2000 and 90 <= h <= 220 and 6 <= age <= 99):
        return result

    h2 = h * h
    bmi_x10 = (w13 * 10000) // h2

    lbm_raw = (
        9.058 * h2 / 10000.0
        + 12.226
        + 0.032 * w13
        - 0.0068 * z
        - 0.0542 * age
    )
    c_sub = 0.8 if is_male else (9.25 if age < 50 else 7.25)
    lbm = lbm_raw - c_sub

    if not smooth:
        if is_male:
            if w13 < 610:  # < 61.0 kg
                lbm *= 0.98
        else:
            if w13 < 500:  # < 50.0 kg
                lbm *= 1.02
            if w13 > 600:  # > 60.0 kg
                lbm *= 0.96
            if h > 160:
                lbm *= 1.03

    fat_kg = (w13 / 10.0) - lbm
    if is_athlete:
        fat_kg = (fat_kg * 0.778 - 0.93) if is_male else (fat_kg * 0.992 - 1.5)

    bfp_x10 = int(max(50.0, min(750.0, fat_kg * 10000.0 / w13)))
    fat_mass_x10 = (bfp_x10 * w13) // 1000

    # Water percentage
    w16 = 1000 - bfp_x10
    water_raw = (7 * w16) // 10
    water_x10 = (water_raw * (98 if water_raw > 500 else 102)) // 100
    if is_athlete:
        water_x10 = int(
            water_x10 * (0.996 if is_male else 0.985) + (4.0 if is_male else 9.0)
        )
    if water_x10 <= 349:
        water_x10 = 350

    # Bone mass (0.1 kg units)
    bone_x10 = int(lbm_raw * 0.5158 - (1.802 if is_male else 2.4569))
    bone_x10 = (bone_x10 - 1) if bone_x10 <= 22 else (bone_x10 + 1)
    if is_athlete:
        if bone_x10 >= 30:
            bone_x10 += 3
        elif bone_x10 >= 20:
            bone_x10 += 2
        else:
            bone_x10 += 1
    bone_x10 = max(5, bone_x10)

    # Body age
    a1 = int(age + 28.428 - 0.1428 * bmi_x10)
    a1 = max(age - 5, min(age + 5, a1))
    a2 = int(0.1724 * bmi_x10 + age - 34.931)
    a2 = max(age - 8, min(age + 8, a2))
    if bmi_x10 < 30:
        body_age = int(0.6 * a1 + 0.4 * a2)
    else:
        body_age = int(0.4 * a1 + 0.6 * a2)
    body_age = max(6, min(99, body_age))

    # BMR
    if is_male:
        bmr = int(1.4916 * w13 + 877.8 - 0.726 * h - 8.976 * age)
    else:
        bmr = int(1.0204 * w13 + 864.6 - 0.3934 * h - 6.204 * age)
    if is_athlete:
        bmr = int(bmr * 1.16 - 149.0)
    bmr = max(500, bmr)

    # Visceral fat level
    if is_male:
        if 0.16 * w13 + 63.0 > h:
            vf = 30.5 * w13 / (0.0826 * h2 - 0.4 * h + 48.0) - 2.9 + 0.15 * age
        else:
            vf = (-0.0015 * h + 0.765) * w13 / 10.0 - 0.143 * h + 0.15 * age - 5.0
    else:
        if 5.0 * h - 130.0 < w13:
            vf = 50.0 * w13 / (0.1158 * h2 + 1.45 * h - 120.0) - 6.0 + 0.07 * age
        else:
            vf = (-0.0024 * h + 0.691) * w13 / 10.0 - 0.027 * h + 0.07 * age - 10.5
    if is_athlete:
        if vf < 2.0:
            vf = 1.0
        elif vf < 10.0:
            vf -= 2.0
        elif vf < 20.0:
            vf *= 0.80
        else:
            vf *= 0.85
    vfal = max(1, min(50, int(vf)))

    ffw_x10 = w13 - fat_mass_x10
    muscle_x10 = max(0, ffw_x10 - bone_x10)
    water_kg_x10 = (water_x10 * w13) // 1000
    skeletal_x10 = max(0, int(water_kg_x10 * 0.832 - 27.354))
    protein_x10 = int(w16 - 1.08 * water_x10 - (bone_x10 * 1000.0) / w13)
    protein_x10 = max(20, min(300, protein_x10))

    s1 = max(10.0, min(300.0, 0.031 * z + 0.94 * bmi_x10 + 1.049 * age - 210.772))
    subcut_kg_x10 = fat_mass_x10 + s1 * (-9.4) / 34.0
    if is_athlete:
        subcut_kg_x10 *= 0.85
    subcut_x10 = max(10, min(600, int(subcut_kg_x10 * 1000.0 / w13)))

    result.update(
        {
            "body_fat": round(bfp_x10 / 10.0, 1),
            "body_fat_mass": round(fat_mass_x10 / 10.0, 1),
            "water_percentage": round(water_x10 / 10.0, 1),
            "bone_mass": round(bone_x10 / 10.0, 1),
            "muscle_mass": round(muscle_x10 / 10.0, 1),
            "skeletal_muscle_mass": round(skeletal_x10 / 10.0, 1),
            "bmr": int(bmr),
            "body_age": int(body_age),
            "visceral_fat": round(float(vfal), 1),
            "protein_ratio": round(protein_x10 / 10.0, 1),
            "subcutaneous_fat_rate": round(subcut_x10 / 10.0, 1),
            "body_type": 8,
        }
    )
    return result


def calc_bodyfat_by_algorithm(
    algorithm: str,
    weight_kg: float,
    height_cm: float,
    age: int,
    is_male: bool,
    z_ohm: float,
    *,
    z_offset: float = 0.0,
    is_child: bool = False,
) -> tuple[float | None, str]:
    """Calculate body fat percentage using the selected algorithm.

    Returns ``(bfp_percent, effective_algorithm)``.
    Adult-calibrated equations automatically fall back to official for children (<18).
    """
    if not weight_kg or weight_kg <= 0 or not height_cm or height_cm <= 0 or not z_ohm:
        return None, algorithm

    z_adj = max(100.0, float(z_ohm) + float(z_offset))

    # Children (<18 or baby profile) fall back to official Bh140 equation
    if is_child and algorithm in (
        ALGO_TANITA_SIRI,
        ALGO_TANITA_BROZEK,
        ALGO_HSIEH_2011,
    ):
        bh = calc_bh140_full(
            weight_kg, height_cm, age, is_male, int(round(z_ohm)), smooth=False, z_offset=0.0
        )
        return bh.get("body_fat"), f"{ALGO_OFFICIAL}_child_fallback"

    if algorithm == ALGO_OFFICIAL:
        # Always compute pure official Bh140 with 0 offset so official baseline stays exact
        bh = calc_bh140_full(
            weight_kg, height_cm, age, is_male, int(round(z_ohm)), smooth=False, z_offset=0.0
        )
        return bh.get("body_fat"), ALGO_OFFICIAL

    if algorithm == ALGO_OFFICIAL_SMOOTH:
        bh = calc_bh140_full(
            weight_kg, height_cm, age, is_male, int(round(z_ohm)), smooth=True, z_offset=z_offset
        )
        return bh.get("body_fat"), ALGO_OFFICIAL_SMOOTH

    if algorithm in (ALGO_TANITA_SIRI, ALGO_TANITA_BROZEK):
        if is_male:
            bd = (
                1.100696
                - 0.107903 * (weight_kg * z_adj / (height_cm * height_cm))
                + 0.00017 * z_adj
            )
            if bd <= 0.5:
                return None, algorithm
            if algorithm == ALGO_TANITA_SIRI:
                bfp = (4.95 / bd - 4.50) * 100.0
            else:
                bfp = (4.57 / bd - 4.142) * 100.0
        else:
            ffm = (
                13.96674
                + 0.348613 * ((height_cm * height_cm) / z_adj)
                + 0.168998 * weight_kg
            )
            bfp = (weight_kg - ffm) / weight_kg * 100.0
        bfp = max(5.0, min(75.0, bfp))
        return round(bfp, 1), algorithm

    if algorithm == ALGO_HSIEH_2011:
        sex_val = 1.0 if is_male else 0.0
        ffm = (
            13.055
            + 0.204 * weight_kg
            + 0.394 * ((height_cm * height_cm) / z_adj)
            - 0.136 * age
            + 8.125 * sex_val
        )
        bfp = (weight_kg - ffm) / weight_kg * 100.0
        bfp = max(5.0, min(75.0, bfp))
        return round(bfp, 1), algorithm

    return None, algorithm


def apply_override_bodyfat(metrics: dict[str, Any], new_bfp: float) -> dict[str, Any]:
    """Return a copy of metrics with body_fat and directly derived metrics updated.

    Recalculates:
    - body_fat, body_fat_mass
    - muscle_mass (FFM - bone_mass)
    - water_percentage (smooth 0.686 * (100 - body_fat), matching Bh140 for bfp < 28.6%)
    - skeletal_muscle_mass (Bh140 water-based formula)
    - protein_ratio (Bh140 conservation identity: 100 - bfp - 1.08*water - bone%)
    - bmr (Katch-McArdle lean-mass equation: 370 + 21.6 * FFM)
    - subcutaneous_fat_rate (shifted by delta_bfp, keeping visceral fat unchanged)
    """
    updated = dict(metrics)
    old_bfp = updated.get("body_fat")
    bfp = round(float(new_bfp), 1)
    updated["official_body_fat"] = old_bfp
    updated["body_fat"] = bfp

    weight = updated.get("weight")
    if weight and isinstance(weight, (int, float)) and weight > 0:
        w = float(weight)
        fat_mass = round(w * (bfp / 100.0), 1)
        ffm = max(0.0, w - fat_mass)
        updated["body_fat_mass"] = fat_mass

        # Water percentage (smooth, monotonic, matches Bh140 below 28.6% BFP)
        water_pct = round(max(35.0, min(75.0, (100.0 - bfp) * 0.686)), 1)
        updated["water_percentage"] = water_pct

        # Skeletal muscle mass (from updated water mass)
        water_kg = w * (water_pct / 100.0)
        updated["skeletal_muscle_mass"] = round(
            max(0.0, water_kg * 0.832 - 2.7354), 1
        )

        # BMR via Katch-McArdle lean-mass formula
        updated["bmr"] = max(500, int(round(370.0 + 21.6 * ffm)))

        bone_mass = updated.get("bone_mass")
        if bone_mass and isinstance(bone_mass, (int, float)) and bone_mass > 0:
            bone = float(bone_mass)
            updated["muscle_mass"] = round(max(0.0, ffm - bone), 1)
            protein_pct = (100.0 - bfp) - 1.08 * water_pct - (bone / w) * 100.0
            updated["protein_ratio"] = round(max(2.0, min(30.0, protein_pct)), 1)

        old_subcut = updated.get("subcutaneous_fat_rate")
        if (
            old_subcut is not None
            and isinstance(old_subcut, (int, float))
            and old_bfp is not None
            and isinstance(old_bfp, (int, float))
        ):
            new_subcut = float(old_subcut) + (bfp - float(old_bfp))
            updated["subcutaneous_fat_rate"] = round(
                max(1.0, min(min(60.0, bfp), new_subcut)), 1
            )

    return updated
