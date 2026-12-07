"""Constants for the EufyLife API integration."""

DOMAIN = "eufylife_api"

# Configuration keys
CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_COUNTRY = "country"
CONF_DATA_LOOKBACK_DAYS = "data_lookback_days"
CONF_SYNC_UNMATCHED_TO_OFFICIAL = "sync_unmatched_to_official"
CONF_OFFICIAL_BODYFAT_ALGORITHM = "official_bodyfat_algorithm"
CONF_COMPARE_BODYFAT_ALGORITHM = "compare_bodyfat_algorithm"
CONF_IMPEDANCE_OFFSET = "impedance_offset"

# Legacy option keys (for seamless migration)
CONF_BODYFAT_ALGORITHM = "bodyfat_algorithm"
CONF_ALGORITHM_DISPLAY_MODE = "algorithm_display_mode"

# Body fat algorithm choices
ALGO_DISABLED = "disabled"
ALGO_OFFICIAL = "official"
ALGO_OFFICIAL_SMOOTH = "official_smooth"
ALGO_TANITA_SIRI = "tanita_siri"
ALGO_TANITA_BROZEK = "tanita_brozek"
ALGO_HSIEH_2011 = "hsieh_2011"

OFFICIAL_ALGORITHM_OPTIONS = [
    ALGO_OFFICIAL,
    ALGO_OFFICIAL_SMOOTH,
    ALGO_TANITA_SIRI,
    ALGO_TANITA_BROZEK,
    ALGO_HSIEH_2011,
]

COMPARE_ALGORITHM_OPTIONS = [
    ALGO_DISABLED,
    ALGO_OFFICIAL,
    ALGO_OFFICIAL_SMOOTH,
    ALGO_TANITA_SIRI,
    ALGO_TANITA_BROZEK,
    ALGO_HSIEH_2011,
]

# Legacy display mode value (for seamless migration)
MODE_OVERRIDE = "override"

# Defaults for Wi-Fi raw/unmatched & bodyfat options
DEFAULT_SYNC_UNMATCHED_TO_OFFICIAL = False
DEFAULT_OFFICIAL_BODYFAT_ALGORITHM = ALGO_OFFICIAL
DEFAULT_COMPARE_BODYFAT_ALGORITHM = ALGO_DISABLED
DEFAULT_IMPEDANCE_OFFSET = 0.0

# API constants
API_BASE_URL = "https://api.eufylife.com"
AUTH_API_BASE_URL = "https://home-api.eufylife.com/v1"
LIGHT_API_BASE_URL = "https://aiot-light-api-pr.eufylife.com"
CLIENT_ID = "eufy-app"
CLIENT_SECRET = "8FHf22gaTKu7MZXqz5zytw"

# Country the integration authenticated with before it stored one per entry.
DEFAULT_COUNTRY = "US"

# User-Agent version - update if EufyLife releases newer app versions
USER_AGENT_VERSION = "3.3.12"

# Default update interval in seconds (5 minutes)
DEFAULT_UPDATE_INTERVAL = 300

# Default data lookback period in days
DEFAULT_DATA_LOOKBACK_DAYS = 30

# Update interval options (in seconds)
UPDATE_INTERVAL_OPTIONS = {
    "1 minute": 60,
    "2 minutes": 120,
    "5 minutes": 300,
    "10 minutes": 600,
    "15 minutes": 900,
    "30 minutes": 1800,
    "1 hour": 3600,
    "2 hours": 7200,
    "6 hours": 21600,
    "12 hours": 43200,
}

# Sensor types
SENSOR_TYPES = {
    "weight": {
        "name": "Weight",
        "device_class": "weight",
        "unit": "kg",
        "icon": "mdi:scale",
    },
    "target_weight": {
        "name": "Target Weight",
        "device_class": "weight",
        "unit": "kg",
        "icon": "mdi:target",
    },
    "body_fat": {
        "name": "Body Fat",
        "unit": "%",
        "icon": "mdi:percent",
    },
    "muscle_mass": {
        "name": "Muscle Mass",
        "device_class": "weight",
        "unit": "kg",
        "icon": "mdi:arm-flex",
    },
    "bmi": {
        "name": "BMI",
        "unit": "kg/m²",
        "icon": "mdi:human",
    },
    "water_percentage": {
        "name": "Water Percentage",
        "unit": "%",
        "icon": "mdi:water-percent",
    },
    "bone_mass": {
        "name": "Bone Mass",
        "device_class": "weight",
        "unit": "kg",
        "icon": "mdi:bone",
    },
    "bmr": {
        "name": "BMR",
        "unit": "kcal/day",
        "icon": "mdi:fire",
    },
    "body_age": {
        "name": "Body Age",
        "unit": "years",
        "icon": "mdi:calendar-account",
    },
    "visceral_fat": {
        "name": "Visceral Fat",
        "unit": "level",
        "icon": "mdi:stomach",
    },
    "protein_ratio": {
        "name": "Protein Ratio",
        "unit": "%",
        "icon": "mdi:food-drumstick",
    },
    "body_fat_alt": {
        "name": "Body Fat (Algorithm)",
        "unit": "%",
        "icon": "mdi:percent-box-outline",
    },
    "impedance": {
        "name": "Impedance",
        "unit": "Ω",
        "icon": "mdi:omega",
    },
}
