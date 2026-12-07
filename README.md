<p align="center">
  <img src=".github/logo.png" alt="Logo" width="150">
</p>

<h1 align="center">EufyLife Scale Integration for Home Assistant</h1>

[![GitHub Release][releases-shield]][releases]
[![License][license-shield]](LICENSE)
[![HACS][hacsbadge]][hacs]

> Scale-only Home Assistant integration forked from [m4ary/eufylife-api-hacs](https://github.com/m4ary/eufylife-api-hacs), adding app-free Wi-Fi scale data sync, optional official cloud write-back, decoded bioelectrical impedance, configurable body composition algorithms, and Home Assistant 2025.12+/2026+ compatibility.

## Features

- 🔐 **Easy UI Setup**: Direct email/password authentication through the Home Assistant UI with automatic silent token refresh and zero extra pip dependencies
- 📶 **App-Free Wi-Fi Scale Sync**: Polls `wifi_scale/raw_data` and `wifi_scale/unmatched_data` directly from EufyLife cloud so Wi-Fi scale weigh-ins (e.g. Smart Scale P2 Pro / P3) appear automatically without opening the mobile app
- ☁️ **Optional Cloud Write-Back**: Optionally calculates full body composition from pending Wi-Fi raw measurements and writes them back to official `/v1/device/bulkData` (cleaning up `wifi_scale/raw_data` so the EufyLife app stays in sync)
- 🧮 **Configurable Body Composition Algorithms**:
  - **Primary Algorithm** (applied to new Wi-Fi scale records and cloud write-back; already-persisted cloud records in `/v1/device/data` are kept verbatim in HA main sensors so Home Assistant always matches Eufy cloud / App):
    - `official`: Eufy / Holtek official `BhTwoLegs140` equation
    - `official_smooth`: Removes the official hard weight/height step discontinuities (e.g. male `< 61.0 kg` × 0.98)
    - `tanita_siri`: Tanita foot-to-foot 50 kHz equation (Jebb et al., 2000, Siri)
    - `tanita_brozek`: Tanita foot-to-foot 50 kHz equation (Jebb et al., 2000, Brožek)
    - `hsieh_2011`: Hsieh et al. (2011) Asian foot-to-foot DXA-calibrated equation
  - When a non-official primary algorithm is selected, directly derived metrics (`body_fat_mass`, `muscle_mass`, `water_percentage`, `skeletal_muscle_mass`, `protein_ratio`, Katch-McArdle `bmr`, `subcutaneous_fat_rate`) are recalculated consistently while `bone_mass`, `visceral_fat`, and `body_age` stay unchanged
  - **Independent Comparison Sensor**: Optional secondary Body Fat sensor (`body_fat_alt`) using any algorithm (recalculates immediately on option changes), or **Disabled** to hide/remove it
  - **Impedance Calibration Offset**: Adjustable offset in `Ω` (`-200` to `+200 Ω`; official Bh140 always uses `0 Ω`)
  - **Child Safety Fallback**: Users under 18 or with `baby` profile always fall back to the official algorithm
- 👥 **Multi-User**: Separate Home Assistant device and sensors per family member
- 🌐 **Translations**: English (`en`) and Simplified Chinese (`zh-Hans`)

## Installation

### HACS (Recommended — Custom Repository)

1. Open **HACS** in Home Assistant
2. Click the **⋮** menu (top right) → **Custom repositories**
3. Enter repository URL: `https://github.com/aureole999/eufylife-scale-hacs`
4. Select Category: **Integration** → click **Add**
5. Search for **EufyLife Scale** in HACS and click **Download**
6. Restart Home Assistant
7. Go to **Settings** → **Devices & services** → **Add Integration** → search for **EufyLife Scale**

### Manual Installation

1. Copy `custom_components/eufylife_scale/` into your Home Assistant `<config>/custom_components/eufylife_scale/` directory
2. Restart Home Assistant
3. Go to **Settings** → **Devices & services** → **Add Integration** → search for **EufyLife Scale**

## Configuration

### Initial Setup

1. Go to **Settings** → **Devices & services** → **Add Integration** → **EufyLife Scale**
2. Enter your EufyLife **Email**, **Password**, **Country Code** (e.g. `US`, `JP`, `CN`, `DE`, `GB`), and **Update Interval** (default: 5 minutes)
3. The integration automatically discovers all family members linked to your account

Use the same direct email/password login that works in the EufyLife app. Accounts created with Google or Apple sign-in may need a Eufy password set first.

### Options

Go to **Settings** → **Devices & services** → **EufyLife Scale** → **Configure** to adjust:

- **Update Interval**: 1 minute to 12 hours
- **Country Code**: 2-letter regional account code
- **Sync Wi-Fi raw/unmatched data back to official Eufy cloud**: When enabled, new pending Wi-Fi scale records are computed with the Primary Algorithm and uploaded to `/v1/device/bulkData` (then cleaned up from `wifi_scale/raw_data`). When disabled, raw records are read-only in Home Assistant.
- **Primary Body Fat Algorithm**: Algorithm used for new Wi-Fi scale records and cloud write-back. Records already persisted in `/v1/device/data` are kept verbatim in HA main sensors.
- **Comparison Body Fat Sensor Algorithm**: Optional secondary algorithm shown in the comparison Body Fat sensor (updates immediately when changed), or **Disabled** to remove it.
- **Impedance Calibration Offset (Ω)**: Calibration offset added to decoded bioelectrical impedance for custom algorithms.

## Sensors

For each family member, the integration creates:

| Sensor | Unit | Description |
| ------ | ---- | ----------- |
| **Weight** | `kg` | Current body weight |
| **Target Weight** | `kg` | Target body weight |
| **Body Fat** | `%` | Primary body fat percentage (matches official cloud `/v1/device/data`) |
| **Muscle Mass** | `kg` | Muscle mass |
| **BMI** | `kg/m²` | Body Mass Index |
| **Water Percentage** | `%` | Body water percentage |
| **Bone Mass** | `kg` | Bone mass |
| **BMR** | `kcal/day` | Basal Metabolic Rate |
| **Body Age** | `years` | Estimated body age |
| **Visceral Fat** | `level` | Visceral fat level |
| **Protein Ratio** | `%` | Protein percentage |
| **Impedance** | `Ω` | Decoded 50 kHz foot-to-foot bioelectrical impedance |
| **Body Fat (Algorithm)** | `%` | Optional comparison body fat sensor (enabled via Options) |

## Services

- `eufylife_scale.refresh_data`: Manually trigger an immediate poll from the EufyLife cloud.

## API Details

- **Authentication**: `POST /v1/user/v2/email/login/`
- **Customer Profiles & Devices**: `GET /v1/user/customers`, `GET /v1/device/`
- **Official Scale Data**: `GET /v1/device/data`
- **Pending Wi-Fi Scale Data**: `GET /v1/device/wifi_scale/raw_data/{device_id}`, `GET /v1/device/wifi_scale/unmatched_data`
- **Optional Cloud Write-Back**: `POST /v1/device/bulkData`, `DELETE /v1/device/wifi_scale/raw_data`

## Disclaimer

This is an unofficial integration. EufyLife and Eufy are trademarks of Anker Innovations Limited.

---

[hacs]: https://github.com/hacs/integration
[hacsbadge]: https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge
[license-shield]: https://img.shields.io/github/license/aureole999/eufylife-scale-hacs.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/aureole999/eufylife-scale-hacs.svg?style=for-the-badge
[releases]: https://github.com/aureole999/eufylife-scale-hacs/releases
