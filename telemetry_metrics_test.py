#!/usr/bin/env python3
import http.client
import logging
import os
import time
import ssl
from opentelemetry import metrics
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter, Compression
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource

# ---------------------------------------------------------------------------
# Logging — equivalent to OTEL_LOG_LEVEL=debug
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)

# OTel SDK internals
logging.getLogger("opentelemetry").setLevel(logging.DEBUG)
logging.getLogger("opentelemetry.sdk.metrics").setLevel(logging.DEBUG)
logging.getLogger("opentelemetry.exporter.otlp").setLevel(logging.DEBUG)

# Tracks any ERROR-level output from the OTel exporter (e.g. 429, TLS failure).
# shutdown() return value alone does not reliably reflect export failures.
class _ExportErrorTracker(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.had_error = False
    def emit(self, _):
        self.had_error = True

_export_error_tracker = _ExportErrorTracker()
logging.getLogger("opentelemetry.exporter.otlp").addHandler(_export_error_tracker)

# HTTP/TLS transport layers — surfaces TLS handshakes, cert errors, timeouts
logging.getLogger("urllib3").setLevel(logging.DEBUG)
logging.getLogger("urllib3.connectionpool").setLevel(logging.DEBUG)
logging.getLogger("urllib3.util.retry").setLevel(logging.DEBUG)  # labels each retry attempt and the reason
logging.getLogger("requests").setLevel(logging.DEBUG)

# http.client dumps raw HTTP traffic (headers + response bodies) — useful for
# seeing the actual 4xx/5xx response body that the OTel exporter doesn't log.
# By default http.client uses print(); redirect it into the logging system.
_http_log = logging.getLogger("http.client")
http.client.HTTPConnection.debuglevel = 1
http.client.print = lambda *args: _http_log.debug(" ".join(args))

log = logging.getLogger("telemetry-tester")

log.info("Python SSL version: %s", ssl.OPENSSL_VERSION)
try:
    import urllib3
    log.info("urllib3 version:    %s", urllib3.__version__)
except ImportError:
    pass

# Use the exact value from telemetry.metrics-endpoint in config.properties
TELEMETRY_ENDPOINT = "https://telemetry.eng.starburstdata.net/v2/metrics"

# Use values that reflect the SEP environment and license
DEPLOYMENT_ENVIRONMENT = "andrew-test"      # node.environment
LICENSE_OWNER = "andrew-test"               # license owner from license file
LICENSE_HASH = "REPLACE_WITH_REAL_HASH"     # license hash from license file
LICENSE_TYPE = "JSON"                       # or AWS / AZURE / GCP, etc.
SERVICE_VERSION = "476-e.7"                 # SEP version

# Increase NUM_EXPORTS / EXPORT_INTERVAL_SECONDS to simulate multi-export scenarios — see README.md
NUM_EXPORTS = 1
EXPORT_INTERVAL_SECONDS = 30

# Seconds before an export attempt times out — increase on slow networks or through a proxy
TIMEOUT = 5.0

# Set to a file path to override the CA trust bundle used for TLS verification — see README.md for test scenarios.
# None = use system default (or REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE env var if set).
CERTIFICATE_FILE = None
# CERTIFICATE_FILE = "wrong-issuer-ca.pem"                  # simulate failure
# CERTIFICATE_FILE = "amazon-root-ca1.pem"                   # confirm correct (Option A)
# CERTIFICATE_FILE = "/etc/pki/tls/certs/ca-bundle.crt"     # confirm correct (Option B) — UBI 9 / RHEL 9 system bundle

if CERTIFICATE_FILE:
    log.info("CA bundle:          %s (certificate_file)", CERTIFICATE_FILE)
elif os.environ.get("REQUESTS_CA_BUNDLE"):
    log.info("CA bundle:          %s (from REQUESTS_CA_BUNDLE)", os.environ["REQUESTS_CA_BUNDLE"])
elif os.environ.get("CURL_CA_BUNDLE"):
    log.info("CA bundle:          %s (from CURL_CA_BUNDLE)", os.environ["CURL_CA_BUNDLE"])
else:
    try:
        import requests.utils
        _default_bundle = requests.utils.DEFAULT_CA_BUNDLE_PATH
    except Exception:
        try:
            import certifi
            _default_bundle = certifi.where()
        except ImportError:
            _default_bundle = "(unknown)"
    log.info("CA bundle:          %s (system default)", _default_bundle)

if CERTIFICATE_FILE and not os.path.isfile(CERTIFICATE_FILE):
    log.error("CERTIFICATE_FILE path does not exist: %s — exiting", CERTIFICATE_FILE)
    raise SystemExit(1)

_https_proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
if _https_proxy:
    log.info("HTTPS proxy:        %s (from HTTPS_PROXY)", _https_proxy)
else:
    log.info("HTTPS proxy:        none")
log.info("Export timeout:     %.1fs", TIMEOUT)

resource = Resource.create(
    {
        "deployment.environment": DEPLOYMENT_ENVIRONMENT,
        "license.owner": LICENSE_OWNER,
        "license.hash": LICENSE_HASH,
        "license.type": LICENSE_TYPE,
        "service.name": "starburst-enterprise",
        "service.version": SERVICE_VERSION,
        "telemetry.sdk.name": "opentelemetry",
        "telemetry.sdk.language": "python",
    }
)

exporter = OTLPMetricExporter(
    endpoint=TELEMETRY_ENDPOINT,
    compression=Compression.Gzip,
    timeout=TIMEOUT,
    certificate_file=CERTIFICATE_FILE,
)

# Background timer is disabled (interval set far beyond any test duration).
# Exports are driven explicitly below so exactly NUM_EXPORTS POSTs are sent.
reader = PeriodicExportingMetricReader(
    exporter=exporter,
    export_interval_millis=999_999_999,
)

provider = MeterProvider(resource=resource, metric_readers=[reader])
metrics.set_meter_provider(provider)
meter = metrics.get_meter("starburst.enterprise.telemetry.test")

counter = meter.create_counter(
    name="starburst_enterprise_telemetry_test_counter",
    description="Test metric from Starburst Enterprise telemetry connectivity test",
    unit="1",
)

log.info("Preparing %d export(s) to %s", NUM_EXPORTS, TELEMETRY_ENDPOINT)
for i in range(NUM_EXPORTS):
    log.info("Generating metric payload...")
    counter.add(1, {"source": "python-test"})
    log.info("[synthetic payload] placeholder metrics record for export")
    if i < NUM_EXPORTS - 1:
        log.info("Export %d/%d — flushing payload and waiting %ds before next...", i + 1, NUM_EXPORTS, EXPORT_INTERVAL_SECONDS)
        if provider.force_flush() is False:
            log.error("Export %d/%d failed — review errors above.", i + 1, NUM_EXPORTS)
        time.sleep(EXPORT_INTERVAL_SECONDS)

log.info("Shutting down MeterProvider — flushing payload and sending HTTP POST...")
if provider.shutdown() is not False and not _export_error_tracker.had_error:
    log.info("Shutdown complete. All exports finished successfully.")
else:
    log.error("Shutdown complete, but one or more exports failed — review errors above.")