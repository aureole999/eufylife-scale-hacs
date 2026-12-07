# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.4.0] - 2026-12-08

### Added
- **App-Free Wi-Fi Scale Sync**: Polls `wifi_scale/raw_data/{device_id}` and `wifi_scale/unmatched_data` directly so Wi-Fi scale weigh-ins appear without opening the EufyLife mobile app.
- **Optional Official Cloud Write-Back**: Configurable option to compute body composition from pending Wi-Fi raw measurements, upload them via `POST /v1/device/bulkData`, and clean up processed `wifi_scale/raw_data` entries.
- **Body Composition Algorithms (`bodyfat_calc.py`)**:
  - Official Eufy/Holtek `BhTwoLegs140` impedance decoder and 13-metric body composition model
  - `official_smooth` (removes hard weight/height step discontinuities such as male `< 61.0 kg`)
  - `tanita_siri` and `tanita_brozek` (Jebb et al., 2000 foot-to-foot 50 kHz equations)
  - `hsieh_2011` (Asian foot-to-foot DXA-calibrated equation)
  - Consistent recalculation of derived metrics (`body_fat_mass`, `muscle_mass`, `water_percentage`, `skeletal_muscle_mass`, `protein_ratio`, Katch-McArdle `bmr`, `subcutaneous_fat_rate`) when a non-official primary algorithm is used
  - Automatic child fallback (`< 18` or `baby` profile) to the official equation
- **Independent Comparison Body Fat Sensor (`body_fat_alt`)**: Configurable secondary algorithm sensor that recalculates immediately on option changes, or can be disabled to hide/remove the entity.
- **Decoded Bioelectrical Impedance Sensor (`impedance`)** and configurable **Impedance Calibration Offset (Ω)**.
- **Translations**: Added `translations/en.json` and `translations/zh-Hans.json`.

### Changed
- Already-persisted official cloud records (`/v1/device/data`) are kept verbatim in Home Assistant main sensors so HA stays strictly synchronized with the EufyLife cloud and mobile app; the comparison sensor remains live-configurable.
- Removed restrictive country allowlist in `hacs.json` for worldwide HACS compatibility.

### Fixed
- Fixed `AttributeError: property 'config_entry' of 'EufyLifeAPIOptionsFlow' object has no setter` on Home Assistant 2025.12+/2026+.
- Sorted `manifest.json` keys for Hassfest compliance and modernized GitHub Actions workflows.

## [2.3.0] - 2026-09-25

### Added
- Eufy E10 light support (Outdoor Pathway `T8L30` and Indoor Floor Lamp `T8L40`), including RGBWW color control, classic presets, segmented DIY mode, and cloud MQTT state synchronization (from upstream `m4ary/eufylife-api-hacs`).

## [1.1.1] - 2025-01-09

### Fixed
- Removed explicit `config_entry` assignment in `OptionsFlow` for Home Assistant 2025.12+ compatibility.

## [1.1.0] - 2025-01-09

### Added
- Configurable update intervals (1 minute to 12 hours) via Options Flow.

## [1.0.0] - 2025-01-09

### Added
- Initial release of EufyLife API integration for Home Assistant.
