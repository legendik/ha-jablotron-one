"""Constants for the Jablotron One integration."""

DOMAIN = "jablotron_one"
MANUFACTURER = "Jablotron"

API_URL = "https://api.jablonet.net/api/2.2"
DEFAULT_POLL_INTERVAL = 30
# Heating devices and panel thermostats change slowly; alarm sections and gates
# use DEFAULT_POLL_INTERVAL.
DEVICE_DATA_INTERVAL = 300
DEFAULT_TIMEOUT = 20

HEADERS = {
    "x-vendor-id": "JABLOTRON:Jablotron",
    "x-client-version": "MYJ-PUB-ANDROID-8.4.0.3211",
    "x-client-device": "Google|Pixel 7|14",
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Accept-Language": "en",
    "accept-encoding": "*",
}

# The app sends a different User-Agent per HTTP stack (MyJABLOTRON 8.4.0.3211, decompiled):
# *.json endpoints go through Volley (ApiInvoker), namespace REST endpoints through OkHttp
# (clientJLT.ApiClient). The app's static Authorization header is deliberately not sent.
JSON_ENDPOINT_HEADERS = {"User-Agent": "Swagger-Codegen/1.0.0/android"}
REST_ENDPOINT_HEADERS = {"User-Agent": "Swagger-Codegen/1.0.0/java"}

# Service types that expose programmable gates and alarm thermostats in the cloud API.
PANEL_SERVICE_TYPES = frozenset({"JA10", "JA100", "JA100F", "JA100M", "JA90", "ATHOS", "ATHOS2"})

# Service types handled by the device/circuit (clientJLT) API.
DEVICE_SERVICE_TYPES = frozenset({"FUTURA", "FUTURA2", "VOLTA", "AMBIENTA", "TCU", "AC116", "AURA"})

# Service types that use the older heating-unit getDevice.json / setDevice.json API.
HEATING_UNIT_SERVICE_TYPES = frozenset({"FUTURA", "FUTURA2"})

# Device type / namespace pairs used in x-client-namespace.
DEVICE_NAMESPACES = {
    "FUTURA": "futura",
    "FUTURA2": "futura2",
    "VOLTA": "volta",
    "AMBIENTA": "ambienta",
    "TCU": "tcu",
    "AC116": "ac116",
    "AURA": "aura",
}
CONF_PIN_CODE = "pin_code"
