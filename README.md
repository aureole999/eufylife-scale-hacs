<p align="center">
  <img src=".github/logo.png" alt="Logo" width="150">
</p>

<h1 align="center">EufyLife API Integration for Home Assistant</h1>

[![GitHub Release][releases-shield]][releases]
[![License][license-shield]](LICENSE)
[![HACS][hacsbadge]][hacs]

> Forked from [m4ary/eufylife-api-hacs](https://github.com/m4ary/eufylife-api-hacs) with direct Wi-Fi scale raw/unmatched data polling (no need to open the EufyLife app), optional cloud write-back, decoded bioelectrical impedance, configurable body composition algorithms, and Home Assistant 2025.12+/2026+ `OptionsFlow` compatibility.

**This integration sets up the following platforms:**

| Platform | Description |
| -------- | ----------- |
| `sensor` | Weight, target weight, body fat, muscle mass, water percentage, bone mass, BMR, body age, visceral fat, protein ratio, BMI, bioelectrical impedance, and optional comparison body fat sensor for each family member |
| `light` | Discover and control Eufy E10 lights (Outdoor Pathway `T8L30`, Indoor Floor Lamp `T8L40`) through the EufyLife cloud |

## Features

- 🔐 **Easy UI Setup**: Direct email/password authentication through Home Assistant UI with automatic silent token refresh
- 📶 **App-Free Wi-Fi Scale Sync**: Polls `wifi_scale/raw_data` and `wifi_scale/unmatched_data` directly from the EufyLife cloud so Wi-Fi scale weigh-ins (e.g. Smart Scale P2 Pro / P3) appear in Home Assistant without opening the mobile app
- ☁️ **Optional Cloud Write-Back**: Optionally calculates full body composition from raw Wi-Fi measurements and writes them back to official `/v1/device/bulkData` (so the EufyLife app stays in sync)
- 🧮 **Configurable Body Fat & Derived Composition Algorithms**:
  - **Primary Algorithm** (used when calculating new Wi-Fi records for cloud write-back; already-persisted cloud records are kept verbatim in HA main sensors so HA always matches Eufy cloud / App):
    - `official`: Eufy / Holtek official `BhTwoLegs140` equation
    - `official_smooth`: Removes the official hard weight/height step jumps (e.g. male `< 61.0 kg` × 0.98)
    - `tanita_siri`: Tanita foot-to-foot 50 kHz equation (Jebb et al., 2000, Siri)
    - `tanita_brozek`: Tanita foot-to-foot 50 kHz equation (Jebb et al., 2000, Brožek)
    - `hsieh_2011`: Hsieh et al. (2011) Asian foot-to-foot DXA-calibrated equation
  - When a non-official primary algorithm is selected, directly derived metrics (`body_fat_mass`, `muscle_mass`, `water_percentage`, `skeletal_muscle_mass`, `protein_ratio`, Katch-McArdle `bmr`, `subcutaneous_fat_rate`) are recalculated consistently while `bone_mass`, `visceral_fat`, and `body_age` stay unchanged
  - **Independent Comparison Sensor**: Optionally enable a second Body Fat sensor (`body_fat_alt`) using any algorithm (updates immediately on option change) or disable it completely
  - **Impedance Calibration Offset**: Adjustable impedance offset in `Ω` (official Bh140 always uses `0 Ω`)
  - **Child Safety Fallback**: Users under 18 or with `baby` profile always fall back to the official algorithm
- 👥 **Multi-User**: Separate Home Assistant device and sensors per family member
- 🌐 **Translations**: English (`en`) and Simplified Chinese (`zh-Hans`)
- 💡 **E10 Lights**: On/off, brightness, native RGBWW picker, classic presets, and segmented DIY control for Eufy E10 series (`T8L30`, `T8L40`)

## Installation

### HACS (Recommended — Custom Repository)

1. Open **HACS** in Home Assistant
2. Click the **⋮** menu (top right) → **Custom repositories**
3. Enter repository URL: `https://github.com/aureole999/eufylife-api-hacs`
4. Select Category: **Integration** → click **Add**
5. Search for **EufyLife API** in HACS and click **Download**
6. Restart Home Assistant
7. Go to **Settings** → **Devices & services** → **Add Integration** → search for **EufyLife API**

### Manual Installation

1. Copy `custom_components/eufylife_api/` into your Home Assistant `<config>/custom_components/eufylife_api/` directory
2. Restart Home Assistant
3. Go to **Settings** → **Devices & services** → **Add Integration** → search for **EufyLife API**

## Configuration

### Initial Setup

1. Go to **Settings** → **Devices & services** → **Add Integration** → **EufyLife API**
2. Enter your EufyLife **Email**, **Password**, **Country Code** (e.g. `US`, `JP`, `GB`, `DE`), and **Update Interval** (default: 5 minutes)
3. The integration automatically discovers your scale family members and supported E10 lights

Use the same direct email/password login that works in the EufyLife app. Accounts created with Google or Apple sign-in may need a Eufy password set first.

### Options

Go to **Settings** → **Devices & services** → **EufyLife API** → **Configure** to adjust:

- **Update Interval**: 1 minute to 12 hours
- **Country Code**: 2-letter regional account code
- **Sync Wi-Fi raw/unmatched data back to official Eufy cloud**: When enabled, new pending Wi-Fi scale measurements are calculated with the selected Primary Algorithm and uploaded to official `/v1/device/bulkData` (cleaning up `wifi_scale/raw_data` afterwards). When disabled, pending raw records are read-only in Home Assistant.
- **Primary Body Fat Algorithm**: Algorithm used for new Wi-Fi scale records and cloud write-back. Records already persisted in official cloud `/v1/device/data` are displayed verbatim in HA main sensors so Home Assistant and the EufyLife app stay identical.
- **Comparison Body Fat Sensor Algorithm**: Optional secondary algorithm displayed in the independent comparison Body Fat sensor (recalculates immediately when changed), or **Disabled** to hide/remove the comparison sensor.
- **Impedance Calibration Offset (Ω)**: Offset added to decoded bioelectrical impedance for custom algorithms (`-200` to `+200 Ω`).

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
| **Body Age** | `years` | Estimated metabolic/body age |
| **Visceral Fat** | `level` | Visceral fat level |
| **Protein Ratio** | `%` | Protein percentage |
| **Impedance** | `Ω` | Decoded 50 kHz foot-to-foot bioelectrical impedance |
| **Body Fat (Algorithm)** | `%` | Optional comparison body fat sensor (enabled via Options) |

## E10 Light Controls

Open the light's more-info panel for brightness, native RGBWW picker (R, G, B, Warm White, Cold White), and classic presets. Existing `light.turn_on`/`light.turn_off` actions work as usual:

```yaml
action: light.turn_on
target:
  entity_id: light.eufy_e10_light
data:
  brightness_pct: 50
  rgbww_color: [255, 128, 0, 255, 0]
```

For segmented DIY colors, animation speed, and direction, use `eufylife_api.set_light_settings`:

```yaml
action: eufylife_api.set_light_settings
target:
  entity_id: light.eufy_e10_light
data:
  colors:
    - [255, 0, 0]
    - [0, 255, 0]
    - [0, 0, 255]
    - [255, 255, 0, 255, 0]
  speed: 5
  direction: 1
```

## API Details

- **Authentication**: `POST /v1/user/v2/email/login`
- **Customer Profiles & Devices**: `GET /v1/user/customers`, `GET /v1/device/`
- **Official Scale Data**: `GET /v1/device/data`
- **Pending Wi-Fi Scale Data**: `GET /v1/device/wifi_scale/raw_data/{device_id}`, `GET /v1/device/wifi_scale/unmatched_data`
- **Optional Cloud Write-Back**: `POST /v1/device/bulkData`, `DELETE /v1/device/wifi_scale/raw_data`
- **E10 Lights**: Encrypted EufyLife AIoT device-list API + certificate-authenticated MQTT

## Disclaimer

This is an unofficial integration. EufyLife and Eufy are trademarks of Anker Innovations Limited.

---

[hacs]: https://github.com/hacs/integration
[hacsbadge]: https://img.shields.io/badge/HACS-Custom-orange.svg?style=for-the-badge
[license-shield]: https://img.shields.io/github/license/aureole999/eufylife-api-hacs.svg?style=for-the-badge
[releases-shield]: https://img.shields.io/github/release/aureole999/eufylife-api-hacs.svg?style=for-the-badge
[releases]: https://github.com/aureole999/eufylife-api-hacs/releases
