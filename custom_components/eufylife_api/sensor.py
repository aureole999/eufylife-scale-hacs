"""Support for EufyLife API sensors."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from typing import Any

import aiohttp

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfMass
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
    UpdateFailed,
)

from .bodyfat_calc import (
    apply_override_bodyfat,
    calc_age_from_birthday,
    calc_bh140_full,
    calc_bodyfat_by_algorithm,
    decode_impedance,
)
from .const import (
    ALGO_DISABLED,
    ALGO_OFFICIAL,
    API_BASE_URL,
    AUTH_API_BASE_URL,
    CONF_ALGORITHM_DISPLAY_MODE,
    CONF_BODYFAT_ALGORITHM,
    CONF_COMPARE_BODYFAT_ALGORITHM,
    CONF_IMPEDANCE_OFFSET,
    CONF_OFFICIAL_BODYFAT_ALGORITHM,
    CONF_SYNC_UNMATCHED_TO_OFFICIAL,
    CONF_UPDATE_INTERVAL,
    DEFAULT_COMPARE_BODYFAT_ALGORITHM,
    DEFAULT_IMPEDANCE_OFFSET,
    DEFAULT_OFFICIAL_BODYFAT_ALGORITHM,
    DEFAULT_SYNC_UNMATCHED_TO_OFFICIAL,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    MODE_OVERRIDE,
    SENSOR_TYPES,
    USER_AGENT_VERSION,
)
from .models import EufyLifeConfigEntry

_LOGGER = logging.getLogger(__name__)


class EufyLifeDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the EufyLife API."""

    def __init__(self, hass: HomeAssistant, entry: EufyLifeConfigEntry) -> None:
        """Initialize."""
        self.entry = entry
        self.session = async_get_clientsession(hass)
        self._last_update_time: datetime | None = None
        self._update_count = 0
        self._last_successful_update: datetime | None = None
        self._consecutive_failures = 0
        self._last_device_timestamp: int | None = None

        # Cached metadata & official baselines
        self._customers_info: dict[str, dict[str, Any]] = {}
        self._customers_fetched_at: float = 0.0
        self._scale_device_ids: set[str] = set()
        self._official_customer_data: dict[str, dict[str, Any]] = {}
        self._uploaded_raw_ids: set[str] = set()
        self._unmatched_pending: list[dict[str, Any]] = []

        if entry.runtime_data.device_id:
            self._scale_device_ids.add(entry.runtime_data.device_id)

        update_interval_seconds = entry.data.get(
            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
        )

        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=update_interval_seconds),
        )

        _LOGGER.info(
            "EufyLife data coordinator initialized (interval=%ds, sync_raw=%s, "
            "official_algo=%s, compare_algo=%s, z_offset=%s)",
            update_interval_seconds,
            self.sync_unmatched_to_official,
            self.official_bodyfat_algorithm,
            self.compare_bodyfat_algorithm,
            self.impedance_offset,
        )

    @property
    def sync_unmatched_to_official(self) -> bool:
        """Whether to upload fetched Wi-Fi raw/unmatched data back to official cloud."""
        return bool(
            self.entry.options.get(
                CONF_SYNC_UNMATCHED_TO_OFFICIAL, DEFAULT_SYNC_UNMATCHED_TO_OFFICIAL
            )
        )

    @property
    def official_bodyfat_algorithm(self) -> str:
        """Primary algorithm used for main Body Fat sensor and cloud upload."""
        opts = self.entry.options
        if CONF_OFFICIAL_BODYFAT_ALGORITHM in opts:
            return str(opts[CONF_OFFICIAL_BODYFAT_ALGORITHM])
        # Legacy migration
        if opts.get(CONF_ALGORITHM_DISPLAY_MODE) == MODE_OVERRIDE:
            return str(
                opts.get(CONF_BODYFAT_ALGORITHM, DEFAULT_OFFICIAL_BODYFAT_ALGORITHM)
            )
        return DEFAULT_OFFICIAL_BODYFAT_ALGORITHM

    @property
    def compare_bodyfat_algorithm(self) -> str:
        """Secondary algorithm for the optional comparison Body Fat sensor."""
        opts = self.entry.options
        if CONF_COMPARE_BODYFAT_ALGORITHM in opts:
            return str(opts[CONF_COMPARE_BODYFAT_ALGORITHM])
        # Legacy migration
        if CONF_BODYFAT_ALGORITHM in opts:
            if opts.get(CONF_ALGORITHM_DISPLAY_MODE) == MODE_OVERRIDE:
                return ALGO_OFFICIAL
            return str(opts[CONF_BODYFAT_ALGORITHM])
        return DEFAULT_COMPARE_BODYFAT_ALGORITHM

    @property
    def impedance_offset(self) -> float:
        """Impedance calibration offset in ohms."""
        try:
            return float(
                self.entry.options.get(
                    CONF_IMPEDANCE_OFFSET, DEFAULT_IMPEDANCE_OFFSET
                )
            )
        except (TypeError, ValueError):
            return DEFAULT_IMPEDANCE_OFFSET

    def _api_headers(self, host: str = "api.eufylife.com") -> dict[str, str]:
        """Build authenticated headers for EufyLife REST endpoints."""
        data = self.entry.runtime_data
        headers = {
            "Host": host,
            "Accept": "*/*",
            "Uid": data.user_id,
            "Accept-Encoding": "gzip, deflate, br",
            "User-Agent": f"Eufylife-iOS-{USER_AGENT_VERSION}-281",
            "Accept-Language": "en-US,en;q=0.9",
            "Token": data.access_token,
        }
        if host == "home-api.eufylife.com":
            headers["category"] = "Health"
        return headers

    async def _async_update_data(self) -> dict[str, Any]:
        """Update data via library."""
        self._update_count += 1
        current_time = datetime.now()
        self._last_update_time = current_time

        try:
            data = await self._fetch_data()

            if data:
                self._last_successful_update = current_time
                self._consecutive_failures = 0
            else:
                self._consecutive_failures += 1
                _LOGGER.warning(
                    "Data update #%d returned empty data. Consecutive failures: %d",
                    self._update_count,
                    self._consecutive_failures,
                )

            return data

        except UpdateFailed:
            self._consecutive_failures += 1
            raise
        except Exception as err:
            self._consecutive_failures += 1
            _LOGGER.error(
                "Data update #%d failed with error: %s. Consecutive failures: %d",
                self._update_count,
                err,
                self._consecutive_failures,
            )
            raise UpdateFailed(f"Error communicating with API: {err}") from err

    async def _async_try_refresh_token(self) -> bool:
        """Attempt a silent token refresh and update runtime_data if successful."""
        from . import async_refresh_token

        refreshed = await async_refresh_token(self.hass, self.entry)
        if refreshed:
            self.entry.runtime_data.access_token = self.entry.data["access_token"]
            self.entry.runtime_data.expires_at = self.entry.data["expires_at"]
            _LOGGER.info("Runtime data updated with refreshed token")
        return refreshed

    async def _ensure_metadata(self) -> None:
        """Fetch customer profiles and scale device IDs (refreshed hourly)."""
        now = time.time()
        if (
            self._customers_info
            and self._scale_device_ids
            and (now - self._customers_fetched_at) < 3600
        ):
            return

        headers = self._api_headers("home-api.eufylife.com")

        # 1. Fetch customer profiles (height, sex, birthday, member_type)
        try:
            async with self.session.get(
                f"{AUTH_API_BASE_URL}/user/customers",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    if isinstance(payload, dict) and payload.get("res_code") == 1:
                        for cust in payload.get("customers") or []:
                            cid = cust.get("id")
                            if cid:
                                self._customers_info[cid] = cust
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.debug("Error fetching EufyLife customer profiles: %s", err)

        # 2. Fetch registered devices to find scale device IDs
        try:
            async with self.session.get(
                f"{AUTH_API_BASE_URL}/device/",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    if isinstance(payload, dict) and payload.get("res_code") == 1:
                        for dev in payload.get("devices") or []:
                            did = dev.get("id")
                            prod = dev.get("product") or {}
                            appliance = (prod.get("appliance") or "").lower()
                            category = (prod.get("category") or "").lower()
                            if did and (
                                appliance == "scale"
                                or category == "health"
                                or "t914" in did.lower()
                            ):
                                self._scale_device_ids.add(did)
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.debug("Error fetching EufyLife devices list: %s", err)

        self._customers_fetched_at = now

    async def _fetch_data(self) -> dict[str, Any]:
        """Fetch official device data plus Wi-Fi scale raw/unmatched data."""
        data = self.entry.runtime_data

        current_time = time.time()
        time_until_expiry = data.expires_at - current_time

        if time_until_expiry <= 300:
            _LOGGER.warning(
                "Token expired or expiring soon (%.1f min), attempting silent refresh...",
                time_until_expiry / 60,
            )
            refreshed = await self._async_try_refresh_token()
            if not refreshed:
                _LOGGER.error(
                    "Silent token refresh failed during update — triggering reauth UI."
                )
                self.entry.async_start_reauth(self.hass)
                raise UpdateFailed(
                    "Token expired and silent refresh failed — please re-authenticate"
                )

        # 1. Ensure customer profiles & scale device IDs are loaded
        await self._ensure_metadata()

        # 2. Fetch official /v1/device/data
        device_data = await self._fetch_device_data()
        if device_data:
            processed_official = await self._process_device_data(device_data)
            for cid, cdata in processed_official.items():
                existing = self._official_customer_data.get(cid)
                new_ts = cdata.get("last_update")
                old_ts = existing.get("last_update") if existing else None
                if not existing or (new_ts and (not old_ts or new_ts >= old_ts)):
                    self._official_customer_data[cid] = cdata

        # 3. Fetch Wi-Fi scale raw_data and unmatched_data
        raw_records = await self._fetch_wifi_scale_pending_data()
        raw_customer_data, upload_candidates = self._process_wifi_raw_records(
            raw_records
        )

        # 4. Optionally upload Wi-Fi raw/unmatched records back to official cloud
        if self.sync_unmatched_to_official and upload_candidates:
            uploaded_ids = await self._upload_records_to_official(upload_candidates)
            if uploaded_ids:
                # Re-fetch official /v1/device/data to pick up newly persisted records
                fresh_official = await self._fetch_device_data()
                if fresh_official:
                    processed_fresh = await self._process_device_data(fresh_official)
                    for cid, cdata in processed_fresh.items():
                        existing = self._official_customer_data.get(cid)
                        new_ts = cdata.get("last_update")
                        old_ts = existing.get("last_update") if existing else None
                        if not existing or (
                            new_ts and (not old_ts or new_ts >= old_ts)
                        ):
                            self._official_customer_data[cid] = cdata

        # 5. Merge official + Wi-Fi raw per customer (newest wins) and apply algorithm options
        all_customer_ids = set(self._official_customer_data.keys()) | set(
            raw_customer_data.keys()
        )
        if not all_customer_ids:
            if self.data:
                return self.data
            return {}

        final_data: dict[str, Any] = {}
        for cid in all_customer_ids:
            off = self._official_customer_data.get(cid)
            raw = raw_customer_data.get(cid)

            chosen: dict[str, Any] | None = None
            if off and raw:
                off_ts = off.get("last_update")
                raw_ts = raw.get("last_update")
                if raw_ts and (not off_ts or raw_ts > off_ts):
                    chosen = dict(raw)
                else:
                    chosen = dict(off)
            elif raw:
                chosen = dict(raw)
            elif off:
                chosen = dict(off)

            if chosen:
                final_data[cid] = self._apply_algorithm_options(cid, chosen)

        return final_data

    async def _fetch_device_data(self) -> list[dict[str, Any]]:
        """Fetch recent official device data from EufyLife API."""
        if self._last_device_timestamp:
            since_timestamp = int(self._last_device_timestamp) + 1
            endpoint_url = f"{API_BASE_URL}/v1/device/data?after={since_timestamp}"
        else:
            since_timestamp = None
            endpoint_url = f"{API_BASE_URL}/v1/device/data"

        headers = self._api_headers("api.eufylife.com")

        try:
            async with self.session.get(
                endpoint_url,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status == 200:
                    device_data = await response.json()
                    actual_data: list[dict[str, Any]] = []
                    if isinstance(device_data, dict):
                        actual_data = device_data.get("data") or []
                        res_code = device_data.get("res_code")
                        if res_code != 1:
                            _LOGGER.warning(
                                "Device data API returned error: res_code=%s, message='%s'",
                                res_code,
                                device_data.get("message", ""),
                            )
                            return []
                    elif isinstance(device_data, list):
                        actual_data = device_data

                    if actual_data:
                        return actual_data

                    if self._last_device_timestamp and since_timestamp:
                        _LOGGER.debug(
                            "No new official device data since %s",
                            datetime.fromtimestamp(since_timestamp - 1).strftime(
                                "%Y-%m-%d %H:%M:%S"
                            ),
                        )
                    return []

                _LOGGER.debug(
                    "Device data request failed with status %d", response.status
                )
                return []

        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.debug("Error fetching device data: %s", err)
            return []

    async def _fetch_wifi_scale_pending_data(self) -> list[dict[str, Any]]:
        """Fetch pending Wi-Fi scale raw_data and unmatched_data from cloud."""
        headers = self._api_headers("home-api.eufylife.com")
        records: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, str]] = set()

        # 1. Per-device wifi_scale/raw_data/{device_id}
        for device_id in sorted(self._scale_device_ids):
            url = f"{AUTH_API_BASE_URL}/device/wifi_scale/raw_data/{device_id}?after=0"
            try:
                async with self.session.get(
                    url,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=20),
                ) as resp:
                    if resp.status == 200:
                        payload = await resp.json()
                        if isinstance(payload, dict) and payload.get("res_code") == 1:
                            for item in payload.get("list") or []:
                                rid = str(item.get("id") or "")
                                key = ("raw", rid or str(item.get("timestamp")))
                                if key in seen_keys:
                                    continue
                                seen_keys.add(key)
                                rec = dict(item)
                                rec["_source"] = "wifi_scale_raw_data"
                                if not rec.get("device_id"):
                                    rec["device_id"] = device_id
                                records.append(rec)
            except Exception as err:  # pylint: disable=broad-except
                _LOGGER.debug(
                    "Error fetching wifi_scale raw_data for %s: %s", device_id, err
                )

        # 2. Account-wide wifi_scale/unmatched_data
        try:
            async with self.session.get(
                f"{AUTH_API_BASE_URL}/device/wifi_scale/unmatched_data",
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 200:
                    payload = await resp.json()
                    if isinstance(payload, dict) and payload.get("res_code") == 1:
                        for item in payload.get("list") or []:
                            rid = str(item.get("id") or "")
                            key = ("unmatched", rid or str(item.get("timestamp")))
                            if key in seen_keys:
                                continue
                            seen_keys.add(key)
                            rec = dict(item)
                            rec["_source"] = "wifi_scale_unmatched_data"
                            records.append(rec)
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.debug("Error fetching wifi_scale unmatched_data: %s", err)

        if records:
            _LOGGER.info(
                "Fetched %d pending Wi-Fi scale raw/unmatched record(s)", len(records)
            )
        return records

    def _get_customer_profile(
        self, customer_id: str, ref_time: datetime | None = None
    ) -> tuple[float | None, int | None, bool, bool]:
        """Return (height_cm, age, is_male, is_child) for a customer."""
        info = self._customers_info.get(customer_id)
        if not info:
            return None, None, True, False
        height = info.get("height")
        height_cm = float(height) if height else None
        age = calc_age_from_birthday(info.get("birthday"), ref_time)
        sex_str = str(info.get("sex") or "Male").lower()
        is_male = sex_str in ("male", "m", "1")
        member_type = str(info.get("member_type") or "adult").lower()
        is_child = member_type in ("baby", "child") or (age is not None and age < 18)
        return height_cm, age, is_male, is_child

    def _process_wifi_raw_records(
        self, raw_records: list[dict[str, Any]]
    ) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
        """Convert Wi-Fi raw/unmatched records into customer data and upload candidates."""
        processed: dict[str, dict[str, Any]] = {}
        upload_candidates: list[dict[str, Any]] = []
        unmatched_no_customer: list[dict[str, Any]] = []

        for rec in raw_records:
            try:
                raw_id = str(rec.get("id") or "")
                ts_raw = rec.get("timestamp")
                if not ts_raw:
                    continue
                ts_int = int(float(ts_raw))
                timestamp = datetime.fromtimestamp(ts_int)

                weight_raw = rec.get("weight")
                if not weight_raw:
                    continue
                weight_kg = round(float(weight_raw), 2)
                if weight_kg <= 0:
                    continue

                imp_raw = rec.get("impedance")
                hr_raw = rec.get("heart_rate")
                device_id = rec.get("device_id") or ""
                customer_id = rec.get("customer_id") or ""
                source_tag = rec.get("_source") or "wifi_scale_raw_data"

                if not customer_id:
                    unmatched_no_customer.append(
                        {
                            "id": raw_id,
                            "weight": weight_kg,
                            "timestamp": timestamp.isoformat(),
                            "impedance": decode_impedance(imp_raw),
                            "source": source_tag,
                        }
                    )
                    continue

                height_cm, age, is_male, is_child = self._get_customer_profile(
                    customer_id, timestamp
                )

                # Calculate official Bh140 body composition from raw weight + impedance
                official_metrics: dict[str, Any] = {"weight": weight_kg}
                if height_cm and age:
                    official_metrics = calc_bh140_full(
                        weight_kg=weight_kg,
                        height_cm=height_cm,
                        age=age,
                        is_male=is_male,
                        imp_enc=imp_raw,
                        smooth=False,
                        z_offset=0.0,
                    )
                else:
                    z_dec = decode_impedance(imp_raw)
                    if z_dec is not None:
                        official_metrics["impedance"] = z_dec

                customer_data: dict[str, Any] = {
                    **official_metrics,
                    "raw_impedance": int(float(imp_raw)) if imp_raw else 0,
                    "last_update": timestamp,
                    "timestamp_unix": ts_int,
                    "device_id": device_id,
                    "product_code": rec.get("product_code") or "eufy T9149",
                    "data_source": source_tag,
                    "raw_data_id": raw_id,
                }
                if hr_raw and float(hr_raw) > 0:
                    customer_data["heart_rate"] = float(hr_raw)

                # Keep newest per customer
                existing = processed.get(customer_id)
                if not existing or timestamp > existing["last_update"]:
                    processed[customer_id] = customer_data

                # Check if candidate for official cloud upload
                official_existing = self._official_customer_data.get(customer_id)
                official_ts = (
                    int(official_existing["last_update"].timestamp())
                    if official_existing and official_existing.get("last_update")
                    else 0
                )
                if (
                    raw_id
                    and raw_id not in self._uploaded_raw_ids
                    and ts_int > official_ts
                    and device_id
                ):
                    upload_candidates.append(
                        {
                            "raw_id": raw_id,
                            "source": source_tag,
                            "customer_id": customer_id,
                            "device_id": device_id,
                            "timestamp": ts_int,
                            "official_metrics": official_metrics,
                            "raw_impedance": int(float(imp_raw)) if imp_raw else 0,
                            "heart_rate": float(hr_raw) if hr_raw else 0.0,
                            "is_child": is_child,
                            "height_cm": height_cm,
                            "age": age,
                            "is_male": is_male,
                        }
                    )

            except Exception as err:  # pylint: disable=broad-except
                _LOGGER.debug("Error processing Wi-Fi raw record %s: %s", rec, err)

        self._unmatched_pending = unmatched_no_customer
        return processed, upload_candidates

    async def _upload_records_to_official(
        self, candidates: list[dict[str, Any]]
    ) -> list[str]:
        """Upload calculated Wi-Fi scale records to official /v1/device/bulkData."""
        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        raw_ids_to_delete: list[str] = []
        all_ids: list[str] = []

        for item in candidates:
            metrics = dict(item["official_metrics"])
            # Apply primary algorithm to uploaded payload if configured to override official
            if (
                self.official_bodyfat_algorithm != ALGO_OFFICIAL
                and metrics.get("impedance")
                and item.get("height_cm")
                and item.get("age")
            ):
                primary_bfp, eff_algo = calc_bodyfat_by_algorithm(
                    algorithm=self.official_bodyfat_algorithm,
                    weight_kg=metrics["weight"],
                    height_cm=item["height_cm"],
                    age=item["age"],
                    is_male=item["is_male"],
                    z_ohm=metrics["impedance"],
                    z_offset=self.impedance_offset,
                    is_child=item["is_child"],
                )
                if primary_bfp is not None and not eff_algo.endswith("_child_fallback"):
                    metrics = apply_override_bodyfat(metrics, primary_bfp)

            weight_dg = int(round(metrics["weight"] * 10.0))
            scale_data = {
                "mode": 0,
                "fat_mode": 0,
                "weight": weight_dg,
                "bmi": float(metrics.get("bmi", 0.0)),
                "body_fat": float(metrics.get("body_fat", 0.0)),
                "body_fat_mass": float(metrics.get("body_fat_mass", 0.0)),
                "subcutaneous_fat_rate": float(
                    metrics.get("subcutaneous_fat_rate", 0.0)
                ),
                "muscle": 0.0,
                "muscle_mass": float(metrics.get("muscle_mass", 0.0)),
                "skeletal_muscle_mass": float(
                    metrics.get("skeletal_muscle_mass", 0.0)
                ),
                "bmr": float(metrics.get("bmr", 0)),
                "bone": 0.0,
                "bone_mass": float(metrics.get("bone_mass", 0.0)),
                "water": float(metrics.get("water_percentage", 0.0)),
                "body_age": int(metrics.get("body_age", 0)),
                "protein_ratio": float(metrics.get("protein_ratio", 0.0)),
                "impedance": float(item.get("raw_impedance", 0)),
                "visceral_fat": float(metrics.get("visceral_fat", 0.0)),
                "heart_rate": float(item.get("heart_rate", 0.0)),
                "body_type": int(metrics.get("body_type", 8)),
                "head_size": 0.0,
                "height": 0.0,
            }

            key = (item["device_id"], item["customer_id"])
            grouped.setdefault(key, []).append(
                {
                    "create_time": int(item["timestamp"]),
                    "raw_data_id": item["raw_id"],
                    "scale_data": scale_data,
                }
            )
            all_ids.append(item["raw_id"])
            if item.get("source") == "wifi_scale_raw_data":
                raw_ids_to_delete.append(item["raw_id"])

        bulk_payload = {
            "bulk_data": [
                {
                    "device_id": dev_id,
                    "customer_id": cust_id,
                    "device_data": dev_data_list,
                }
                for (dev_id, cust_id), dev_data_list in grouped.items()
            ]
        }

        headers = self._api_headers("home-api.eufylife.com")
        headers["Content-Type"] = "application/json"

        try:
            async with self.session.post(
                f"{AUTH_API_BASE_URL}/device/bulkData",
                headers=headers,
                json=bulk_payload,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                body = await resp.json()
                if resp.status == 200 and isinstance(body, dict) and body.get("res_code") == 1:
                    _LOGGER.info(
                        "Uploaded %d Wi-Fi scale record(s) to official /v1/device/bulkData "
                        "(official_algo=%s, z_offset=%s)",
                        len(all_ids),
                        self.official_bodyfat_algorithm,
                        self.impedance_offset,
                    )
                    self._uploaded_raw_ids.update(all_ids)

                    # Clean up processed raw_data entries so official app won't double-import
                    if raw_ids_to_delete:
                        try:
                            async with self.session.delete(
                                f"{AUTH_API_BASE_URL}/device/wifi_scale/raw_data",
                                headers=headers,
                                json={"data_ids": raw_ids_to_delete},
                                timeout=aiohttp.ClientTimeout(total=20),
                            ) as del_resp:
                                _LOGGER.debug(
                                    "DELETE wifi_scale/raw_data status=%d",
                                    del_resp.status,
                                )
                        except Exception as del_err:  # pylint: disable=broad-except
                            _LOGGER.debug(
                                "Error deleting processed raw_data ids: %s", del_err
                            )
                    return all_ids

                _LOGGER.warning(
                    "Failed to upload bulkData (status=%d, body=%s)",
                    resp.status,
                    body,
                )
        except Exception as err:  # pylint: disable=broad-except
            _LOGGER.warning("Exception uploading Wi-Fi scale bulkData: %s", err)

        return []

    def _apply_algorithm_options(
        self, customer_id: str, customer_data: dict[str, Any]
    ) -> dict[str, Any]:
        """Apply primary (override) algorithm and optional comparison algorithm."""
        rec = dict(customer_data)
        weight = rec.get("weight")
        z_ohm = rec.get("impedance")
        if z_ohm is None and rec.get("raw_impedance"):
            z_ohm = decode_impedance(rec.get("raw_impedance"))
            if z_ohm is not None:
                rec["impedance"] = z_ohm

        height_cm, age, is_male, is_child = self._get_customer_profile(
            customer_id, rec.get("last_update")
        )

        primary_algo = self.official_bodyfat_algorithm
        compare_algo = self.compare_bodyfat_algorithm

        rec["official_bodyfat_algorithm"] = primary_algo
        rec["compare_bodyfat_algorithm"] = compare_algo
        rec["impedance_offset"] = self.impedance_offset

        is_from_cloud = rec.get("data_source") == "device_data"

        if weight and z_ohm and height_cm and age:
            # Always compute pure official Bh140 reference for attributes/comparison
            pure_official_bfp, _ = calc_bodyfat_by_algorithm(
                algorithm=ALGO_OFFICIAL,
                weight_kg=float(weight),
                height_cm=height_cm,
                age=age,
                is_male=is_male,
                z_ohm=float(z_ohm),
                z_offset=0.0,
                is_child=is_child,
            )
            if pure_official_bfp is not None:
                rec["pure_official_body_fat"] = pure_official_bfp

            # 1. Primary sensors:
            # - Records already in official cloud (/v1/device/data) are kept verbatim
            #   so HA main sensors always match Eufy cloud / App.
            # - Only apply primary algorithm locally for pending Wi-Fi raw records
            #   not yet persisted to /v1/device/data (e.g. when cloud write-back is off).
            if is_from_cloud:
                rec["effective_official_algorithm"] = "cloud_device_data"
            elif primary_algo != ALGO_OFFICIAL:
                primary_bfp, eff_primary = calc_bodyfat_by_algorithm(
                    algorithm=primary_algo,
                    weight_kg=float(weight),
                    height_cm=height_cm,
                    age=age,
                    is_male=is_male,
                    z_ohm=float(z_ohm),
                    z_offset=self.impedance_offset,
                    is_child=is_child,
                )
                rec["effective_official_algorithm"] = eff_primary
                if primary_bfp is not None and not eff_primary.endswith(
                    "_child_fallback"
                ):
                    rec = apply_override_bodyfat(rec, primary_bfp)
                    rec["derived_from_override"] = True
            else:
                rec["effective_official_algorithm"] = ALGO_OFFICIAL

            # 2. Optional comparison sensor algorithm (always recalculated live)
            if compare_algo != ALGO_DISABLED:
                compare_bfp, eff_compare = calc_bodyfat_by_algorithm(
                    algorithm=compare_algo,
                    weight_kg=float(weight),
                    height_cm=height_cm,
                    age=age,
                    is_male=is_male,
                    z_ohm=float(z_ohm),
                    z_offset=self.impedance_offset,
                    is_child=is_child,
                )
                if compare_bfp is not None:
                    rec["body_fat_alt"] = compare_bfp
                    rec["effective_compare_algorithm"] = eff_compare
        else:
            rec["effective_official_algorithm"] = (
                "cloud_device_data" if is_from_cloud else primary_algo
            )

        return rec

    async def _process_device_data(
        self, device_data: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Process official device data into customer format."""
        processed_data: dict[str, dict[str, Any]] = {}
        latest_timestamp = self._last_device_timestamp

        for i, record in enumerate(device_data):
            try:
                customer_id = record.get("customer_id")
                if not customer_id:
                    continue

                scale_data = record.get("scale_data", {})
                if not scale_data:
                    continue

                timestamp = None
                update_time = record.get("update_time") or record.get("create_time")
                if update_time:
                    try:
                        timestamp = datetime.fromtimestamp(update_time)
                        if latest_timestamp is None or update_time > latest_timestamp:
                            latest_timestamp = update_time
                    except Exception:  # pylint: disable=broad-except
                        pass

                customer_data: dict[str, Any] = {"data_source": "device_data"}

                weight_decigrams = scale_data.get("weight")
                if weight_decigrams and isinstance(weight_decigrams, (int, float)):
                    customer_data["weight"] = round(weight_decigrams / 10.0, 2)
                    customer_data["device_weight"] = True

                body_fat = scale_data.get("body_fat")
                if body_fat and isinstance(body_fat, (int, float)):
                    customer_data["body_fat"] = round(float(body_fat), 2)
                    customer_data["device_body_fat"] = True

                muscle_mass = scale_data.get("muscle_mass")
                if muscle_mass and isinstance(muscle_mass, (int, float)):
                    customer_data["muscle_mass"] = round(float(muscle_mass), 2)
                    customer_data["device_muscle_mass"] = True

                bmi = scale_data.get("bmi")
                if bmi and isinstance(bmi, (int, float)):
                    customer_data["bmi"] = round(float(bmi), 2)
                    customer_data["device_bmi"] = True

                water_percentage = scale_data.get("water")
                if water_percentage and isinstance(water_percentage, (int, float)):
                    customer_data["water_percentage"] = round(
                        float(water_percentage), 2
                    )
                    customer_data["device_water_percentage"] = True

                bone_mass = scale_data.get("bone_mass")
                if bone_mass and isinstance(bone_mass, (int, float)):
                    customer_data["bone_mass"] = round(float(bone_mass), 2)
                    customer_data["device_bone_mass"] = True

                bmr = scale_data.get("bmr")
                if bmr and isinstance(bmr, (int, float)):
                    customer_data["bmr"] = int(bmr)
                    customer_data["device_bmr"] = True

                body_age = scale_data.get("body_age")
                if body_age and isinstance(body_age, (int, float)):
                    customer_data["body_age"] = int(body_age)
                    customer_data["device_body_age"] = True

                visceral_fat = scale_data.get("visceral_fat")
                if visceral_fat and isinstance(visceral_fat, (int, float)):
                    customer_data["visceral_fat"] = round(float(visceral_fat), 2)
                    customer_data["device_visceral_fat"] = True

                protein_ratio = scale_data.get("protein_ratio")
                if protein_ratio and isinstance(protein_ratio, (int, float)):
                    customer_data["protein_ratio"] = round(float(protein_ratio), 2)
                    customer_data["device_protein_ratio"] = True

                raw_imp = scale_data.get("impedance")
                if raw_imp and isinstance(raw_imp, (int, float)):
                    customer_data["raw_impedance"] = int(raw_imp)
                    z_dec = decode_impedance(raw_imp)
                    if z_dec is not None:
                        customer_data["impedance"] = z_dec

                if timestamp:
                    customer_data["last_update"] = timestamp
                    customer_data["device_timestamp"] = True

                device_id = record.get("device_id")
                product_code = record.get("product_code")
                if device_id:
                    customer_data["device_id"] = device_id
                    self._scale_device_ids.add(device_id)
                if product_code:
                    customer_data["product_code"] = product_code

                if any(
                    key in customer_data
                    for key in ["weight", "body_fat", "muscle_mass", "bmi"]
                ):
                    existing = processed_data.get(customer_id)
                    if not existing:
                        processed_data[customer_id] = customer_data
                    else:
                        existing_ts = existing.get("last_update")
                        if timestamp and existing_ts and timestamp > existing_ts:
                            processed_data[customer_id] = customer_data

            except Exception as err:  # pylint: disable=broad-except
                _LOGGER.warning("Error processing device record #%d: %s", i, err)
                continue

        if latest_timestamp is not None:
            self._last_device_timestamp = latest_timestamp

        return processed_data

    def update_interval_from_config(self) -> None:
        """Update the coordinator's update interval from config entry."""
        new_interval_seconds = self.entry.data.get(
            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
        )
        new_interval = timedelta(seconds=new_interval_seconds)

        if new_interval != self.update_interval:
            self.update_interval = new_interval

    async def async_request_refresh(self) -> None:
        """Request a manual refresh of data."""
        await super().async_request_refresh()

    def reset_device_timestamp(self) -> None:
        """Reset the device timestamp to force full data reload on next update."""
        self._last_device_timestamp = None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EufyLifeConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up EufyLife API sensor based on a config entry."""
    if not entry.runtime_data.customer_ids:
        _LOGGER.info("No EufyLife scale customers found; skipping scale polling")
        return

    coordinator = EufyLifeDataUpdateCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    compare_enabled = coordinator.compare_bodyfat_algorithm != ALGO_DISABLED
    ent_reg = er.async_get(hass)

    entities = []
    for customer_id in entry.runtime_data.customer_ids:
        for sensor_type in SENSOR_TYPES:
            if sensor_type == "body_fat_alt" and not compare_enabled:
                # Remove comparison sensor cleanly when disabled
                uid = f"{entry.entry_id}_{customer_id}_{sensor_type}"
                existing_eid = ent_reg.async_get_entity_id("sensor", DOMAIN, uid)
                if existing_eid:
                    ent_reg.async_remove(existing_eid)
                continue
            entities.append(
                EufyLifeSensorEntity(
                    coordinator=coordinator,
                    entry=entry,
                    customer_id=customer_id,
                    sensor_type=sensor_type,
                )
            )

    async_add_entities(entities)


class EufyLifeSensorEntity(CoordinatorEntity, SensorEntity):
    """Representation of a EufyLife sensor."""

    def __init__(
        self,
        coordinator: EufyLifeDataUpdateCoordinator,
        entry: EufyLifeConfigEntry,
        customer_id: str,
        sensor_type: str,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)

        self.entry = entry
        self.customer_id = customer_id
        self.sensor_type = sensor_type
        self._attr_unique_id = f"{entry.entry_id}_{customer_id}_{sensor_type}"

        sensor_config = SENSOR_TYPES[sensor_type]
        self._attr_name = f"{sensor_config['name']}"
        self._attr_icon = sensor_config.get("icon")

        if sensor_config.get("device_class") == "weight":
            self._attr_device_class = SensorDeviceClass.WEIGHT
            self._attr_native_unit_of_measurement = UnitOfMass.KILOGRAMS
        else:
            self._attr_native_unit_of_measurement = sensor_config.get("unit")

        self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information about this EufyLife device."""
        return DeviceInfo(
            identifiers={(DOMAIN, f"{self.entry.entry_id}_{self.customer_id}")},
            name=f"EufyLife Customer {self.customer_id[:8]}",
            manufacturer="EufyLife",
            model="Smart Scale",
            sw_version="1.0.0",
        )

    @property
    def native_value(self) -> float | int | None:
        """Return the state of the sensor."""
        if not self.coordinator.data:
            return None

        customer_data = self.coordinator.data.get(self.customer_id)
        if not customer_data:
            return None

        value = customer_data.get(self.sensor_type)
        if value is None:
            return None

        if self.sensor_type in (
            "weight",
            "target_weight",
            "muscle_mass",
            "bone_mass",
            "body_fat",
            "body_fat_alt",
            "water_percentage",
            "visceral_fat",
            "protein_ratio",
            "bmi",
        ):
            return round(float(value), 2)
        if self.sensor_type in ("bmr", "body_age", "impedance"):
            return int(value)

        return value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the state attributes."""
        if not self.coordinator.data:
            return None

        customer_data = self.coordinator.data.get(self.customer_id)
        if not customer_data:
            return None

        attrs: dict[str, Any] = {}

        if customer_data.get("last_update"):
            attrs["last_update"] = customer_data["last_update"].isoformat()

        attrs["customer_id"] = self.customer_id[:8]

        interval_seconds = self.entry.data.get(
            CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL
        )
        attrs["update_interval"] = f"{interval_seconds} seconds"

        if hasattr(self.coordinator, "_update_count"):
            attrs["update_count"] = self.coordinator._update_count
            attrs["consecutive_failures"] = self.coordinator._consecutive_failures
            if self.coordinator._last_successful_update:
                attrs["last_successful_update"] = (
                    self.coordinator._last_successful_update.isoformat()
                )

        attrs["data_source"] = customer_data.get("data_source", "device_data")

        if customer_data.get(f"device_{self.sensor_type}"):
            attrs["from_device_data"] = True

        if customer_data.get("device_id"):
            attrs["device_id"] = customer_data["device_id"]
        if customer_data.get("product_code"):
            attrs["product_code"] = customer_data["product_code"]

        if self.sensor_type in ("body_fat", "body_fat_alt", "impedance"):
            attrs["official_bodyfat_algorithm"] = customer_data.get(
                "official_bodyfat_algorithm"
            )
            attrs["effective_official_algorithm"] = customer_data.get(
                "effective_official_algorithm"
            )
            attrs["compare_bodyfat_algorithm"] = customer_data.get(
                "compare_bodyfat_algorithm"
            )
            if customer_data.get("effective_compare_algorithm"):
                attrs["effective_compare_algorithm"] = customer_data.get(
                    "effective_compare_algorithm"
                )
            attrs["impedance_offset"] = customer_data.get("impedance_offset", 0.0)
            if customer_data.get("pure_official_body_fat") is not None:
                attrs["pure_official_body_fat"] = customer_data[
                    "pure_official_body_fat"
                ]
            if customer_data.get("impedance") is not None:
                attrs["impedance_ohm"] = customer_data["impedance"]

        if self.sensor_type in (
            "muscle_mass",
            "water_percentage",
            "protein_ratio",
            "bmr",
        ):
            if customer_data.get("derived_from_override"):
                attrs["effective_official_algorithm"] = customer_data.get(
                    "effective_official_algorithm"
                )
                attrs["derived_from_override"] = True
                if self.sensor_type == "bmr":
                    attrs["bmr_formula"] = "katch_mcardle"

        if self.sensor_type == "weight" and self.coordinator._unmatched_pending:
            attrs["unmatched_pending_count"] = len(self.coordinator._unmatched_pending)
            attrs["unmatched_pending_records"] = self.coordinator._unmatched_pending[
                :5
            ]

        return attrs
