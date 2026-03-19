# Starburst Telemetry Tester

Scripts for validating connectivity and telemetry submission to the Starburst Enterprise (SEP) telemetry endpoint. Designed to be run manually during deployment validation or troubleshooting. Output is equivalent to running SEP with `OTEL_LOG_LEVEL=debug` — TLS handshakes, HTTP headers, response bodies, and retry attempts are all visible in the log.

## Scripts

| Script | Signal | Endpoint |
|---|---|---|
| `telemetry_metrics_test.py` | Metrics | `/v2/metrics` |
| `telemetry_logs_test.py` | Logs | `/v2/logs` |

## Prerequisites

**Intended platform:** Red Hat Universal Base Image 9 Minimal (UBI 9 / RHEL 9), which is the base image for the standard SEP container. The scripts may also run on a similar RHEL-based Linux host on the same network as SEP, but differences in environment (CA trust store, proxy configuration, network path) can affect outcomes and skew troubleshooting results. Running from an unrelated host such as a local laptop is not recommended.

Python 3.10+

Install dependencies:
```bash
pip install -r requirements.txt
```

To install exact versions confirmed working (Python 3.10, UBI 9 / RHEL 9, OpenSSL 3.0.2):
```bash
pip install -r requirements-lock.txt
```

## Configuration

Set these variables at the top of each script before running:

| Variable | Description | Where to find it |
|---|---|---|
| `TELEMETRY_ENDPOINT` | Full URL of the telemetry endpoint | `config.properties`: `telemetry.metrics-endpoint` / `telemetry.logs-endpoint` |
| `DEPLOYMENT_ENVIRONMENT` | Value of `node.environment` | `config.properties` |
| `LICENSE_OWNER` | License owner name | SEP license file |
| `LICENSE_HASH` | License hash | SEP license file |
| `LICENSE_TYPE` | License type (`JSON`, `AWS`, `AZURE`, `GCP`) | SEP license file |
| `SERVICE_VERSION` | SEP version string | SEP installation |
| `NUM_EXPORTS` | Number of POST requests to send per run | Default: `1` |
| `EXPORT_INTERVAL_SECONDS` | Seconds between exports when `NUM_EXPORTS > 1` | Default: `30` |
| `TIMEOUT` | Seconds before each individual export attempt times out — increase on slow networks or through a proxy | Default: `5.0` |
| `CERTIFICATE_FILE` | Path to a CA trust bundle file to override TLS verification — see [CERTIFICATE_FILE scenarios](#certificate_file-scenarios). Resolved relative to the working directory; run the script from its own directory or use an absolute path. | Default: `None` (system trust store) |

## Running

```bash
python3 telemetry_metrics_test.py
python3 telemetry_logs_test.py
```

> **Important:** Run these scripts from the SEP host itself, or from a sidecar container with the same network path, proxy configuration, and CA trust store as the SEP process. A successful result from a different host (such as a local laptop) does not confirm that SEP can reach the endpoint — and a failure from a different host does not mean SEP is affected. The value of this tool is in replicating SEP's exact connection environment.

## Successful output

On a successful run you will see the Python and urllib3 versions logged at startup, followed by the active CA bundle path, proxy configuration, and then each step of the payload lifecycle — generating the payload, queuing it, and flushing it — before opening a single HTTPS connection to port 443. The `http.client` debug lines will show the POST request headers and the server's response headers. The `urllib3.connectionpool` line will confirm `200` status. The final line from `telemetry-tester` will read `Shutdown complete. All exports finished successfully.`

When `CERTIFICATE_FILE` is `None` (the default) the script uses the system trust store, which is the same behaviour as a default SEP installation. The active bundle path, proxy URL, and timeout are logged at startup so the full connection configuration is always visible in the output.

Example successful output (metrics script — the logs script follows the same pattern, with an additional `telemetry-tester.payload` line between "Generating log record payload..." and the shutdown):

```
2026-03-19T08:31:07 [INFO    ] telemetry-tester: Python SSL version: OpenSSL 3.0.2 15 Mar 2022
2026-03-19T08:31:07 [INFO    ] telemetry-tester: urllib3 version:    2.2.3
2026-03-19T08:31:07 [INFO    ] telemetry-tester: CA bundle:          /etc/pki/tls/certs/ca-bundle.crt (system default)
2026-03-19T08:31:07 [INFO    ] telemetry-tester: HTTPS proxy:        none
2026-03-19T08:31:07 [INFO    ] telemetry-tester: Export timeout:     5.0s
2026-03-19T08:31:07 [INFO    ] telemetry-tester: Preparing 1 export(s) to https://telemetry.eng.starburstdata.net/v2/metrics
2026-03-19T08:31:07 [INFO    ] telemetry-tester: Generating metric payload...
2026-03-19T08:31:07 [INFO    ] telemetry-tester: [synthetic payload] placeholder metrics record for export
2026-03-19T08:31:07 [INFO    ] telemetry-tester: Shutting down MeterProvider — flushing payload and sending HTTP POST...
2026-03-19T08:31:07 [DEBUG   ] urllib3.connectionpool: Starting new HTTPS connection (1): telemetry.eng.starburstdata.net:443
2026-03-19T08:31:07 [DEBUG   ] http.client: send: b'POST /v2/metrics HTTP/1.1\r\n...'
2026-03-19T08:31:08 [DEBUG   ] http.client: reply: 'HTTP/1.1 200 OK\r\n'
2026-03-19T08:31:08 [DEBUG   ] urllib3.connectionpool: https://telemetry.eng.starburstdata.net:443 "POST /v2/metrics HTTP/1.1" 200 0
2026-03-19T08:31:08 [INFO    ] telemetry-tester: Shutdown complete. All exports finished successfully.
```

---

## Test scenarios

The following scenarios can be used to validate what the log output looks like under specific failure conditions. Each scenario requires a small change to the script — either swapping `TELEMETRY_ENDPOINT` or setting `CERTIFICATE_FILE` to a specific file path.

### TLS and certificate failures

#### CERTIFICATE_FILE scenarios

`CERTIFICATE_FILE` **replaces** the system CA bundle entirely — only the certificates in that file are trusted. The server sends its own intermediate certificates during the TLS handshake; the file needs to contain the root CA that anchors them, nothing more.

Set `CERTIFICATE_FILE` at the top of the script to the relevant file path. Only one value should be active at a time — set the others back to `None`.

| Value | What it simulates | Key signal in log output |
|---|---|---|
| `"wrong-issuer-ca.pem"` | A valid CA cert that has no relationship to the endpoint's certificate chain — simulates a misconfigured truststore | `CERTIFICATE_VERIFY_FAILED` / `unable to get local issuer certificate` from `opentelemetry.exporter.otlp` |
| `"amazon-root-ca1.pem"` | Amazon Root CA 1 — the self-signed root CA that anchors the endpoint's certificate chain, used as a standalone trust bundle | `200 OK` — identical to default behaviour |
| `"/etc/pki/tls/certs/ca-bundle.crt"` | Explicitly using the UBI 9 / RHEL 9 system CA bundle | `200 OK` — confirms the system trust store is healthy |

To reproduce each scenario, set `CERTIFICATE_FILE` to the relevant value, run the script, and observe the output. The active bundle path is confirmed in the startup log. For the failure case, expect the exporter to retry twice with exponential backoff before logging a final failure from `opentelemetry.exporter.otlp`.

When `CERTIFICATE_FILE` is set it takes precedence over `REQUESTS_CA_BUNDLE` — the startup log always reflects which source is active.

#### Endpoint swap scenarios

Change `TELEMETRY_ENDPOINT` to one of the following. These endpoints are hosted by [badssl.com](https://badssl.com), a purpose-built service for testing TLS error handling.

| Endpoint | What it simulates | Key signal in log output |
|---|---|---|
| `https://expired.badssl.com/` | Server certificate past its expiry date | `CERTIFICATE_VERIFY_FAILED: certificate has expired` |
| `https://self-signed.badssl.com/` | Server presents a self-signed certificate not trusted by the system CA bundle | `CERTIFICATE_VERIFY_FAILED: self-signed certificate` |
| `https://wrong.host.badssl.com/` | Certificate issued for a different hostname | `CERTIFICATE_VERIFY_FAILED: hostname mismatch` |

For all three, expect the same retry-then-fail pattern as the wrong issuer scenario.

### Connectivity failures

Change `TELEMETRY_ENDPOINT` to simulate network-level failures before TLS is involved. Examples below use `/v2/metrics` — substitute `/v2/logs` when running the logs script.

| Endpoint | What it simulates | Key signal in log output |
|---|---|---|
| `https://localhost:9999/v2/metrics` | Port not listening — equivalent to a firewall blocking egress | `ConnectionRefusedError` |
| `https://telemetry.nonexistent.invalid/v2/metrics` | DNS resolution failure — hostname does not resolve | `socket.gaierror: Name or service not known` |
| `https://telemetry.eng.starburstdata.net:80/v2/metrics` | TLS handshake timeout — server speaks HTTP on port 80, not TLS | Multiple connection attempts with no TLS error, ends with `timeout, max retries or shutdown` |

### Corporate TLS inspection proxy

A TLS inspection proxy (common in enterprise environments) intercepts outbound HTTPS traffic, terminates the TLS connection, and re-signs the response using the corporate CA. From the client's perspective, the server's certificate appears to be issued by the corporate CA rather than Amazon. If the corporate CA is not in the client's trust store, every export fails with a certificate verification error.

#### Mapping SEP proxy configuration to the script

SEP configures its proxy via `config.properties`. The table below shows how each property maps to a simulation mechanism in this script:

| SEP `config.properties` property | Script equivalent |
|---|---|
| `telemetry.http-client.http-proxy=host:port` | Set `HTTPS_PROXY=http://host:port` in your shell before running |
| `telemetry.http-client.http-proxy.secure=true` | Change the scheme: `HTTPS_PROXY=https://host:port` |
| `telemetry.http-client.trust-store-path=path/to/truststore.jks` | Export the proxy CA cert from the JKS to PEM format (see below), then set `CERTIFICATE_FILE` or `REQUESTS_CA_BUNDLE` to the resulting PEM file |
| `telemetry.http-client.trust-store-password=<password>` | Used only when exporting from the JKS — not needed at runtime |

The active proxy URL is always logged at startup (`HTTPS proxy: ...`) so it is visible in every run.

**Exporting a proxy CA certificate from a JKS truststore to PEM:**

```bash
# List available aliases in the truststore
keytool -list -keystore path/to/truststore.jks -storepass <password>

# Export the proxy CA cert to PEM
keytool -exportcert -keystore path/to/truststore.jks \
  -alias <alias> -storepass <password> -rfc -file proxy-ca.pem
```

Then set `CERTIFICATE_FILE = "proxy-ca.pem"` in the script, or pass it via `REQUESTS_CA_BUNDLE=proxy-ca.pem` without modifying the script.

#### Scenarios

These scenarios use the `REQUESTS_CA_BUNDLE` environment variable, which the `requests` library (used internally by the OTel exporter) respects when `CERTIFICATE_FILE` is `None`. Ensure `CERTIFICATE_FILE` is set to `None` before using this approach.

| Command | What it simulates | Key signal in log output |
|---|---|---|
| `REQUESTS_CA_BUNDLE=wrong-issuer-ca.pem python3 telemetry_metrics_test.py` | Corporate proxy CA present in trust store but does not match the endpoint's certificate chain | `CERTIFICATE_VERIFY_FAILED` / `unable to get local issuer certificate` |
| `REQUESTS_CA_BUNDLE=amazon-root-ca1.pem python3 telemetry_metrics_test.py` | Minimal explicit trust store containing only the correct root CA — confirms the export path works with a stripped-down bundle | `200 OK` |
| `REQUESTS_CA_BUNDLE=/etc/pki/tls/certs/ca-bundle.crt python3 telemetry_metrics_test.py` | Full UBI 9 / RHEL 9 system bundle set explicitly via environment — matches how a correctly configured proxy deployment would look | `200 OK` |
| `HTTPS_PROXY=http://user:pass@proxy.corp.example.com:8080 python3 telemetry_metrics_test.py` | Proxy that requires authentication — the credentials are passed directly in the URL | `200 OK` if credentials are valid; `ProxyError` / `407 Proxy Authentication Required` if missing or incorrect |

> **Note:** Credentials embedded in a URL are visible in shell history. For production use, set `HTTPS_PROXY` in a non-interactive environment or use a credentials manager rather than passing them inline. One practical alternative is `~/.netrc`: add an entry for the proxy host and set `HTTPS_PROXY` without credentials — the `requests` library will look them up automatically at runtime:
> ```
> # ~/.netrc
> machine proxy.corp.example.com
> login myuser
> password mypassword
> ```
> Then run: `HTTPS_PROXY=http://proxy.corp.example.com:8080 python3 telemetry_metrics_test.py`

### Rate limiting

Set `NUM_EXPORTS = 3` and `EXPORT_INTERVAL_SECONDS = 5` at the top of the script. This sends three POST requests spaced 5 seconds apart, which is fast enough to trigger the endpoint's rate limiter.

The second or third request will return `429`. Look for a WARNING from `opentelemetry.exporter.otlp` containing the 429 status code. Note that the HTTP reason phrase for this endpoint's 429 response is empty — the reason is visible in the `x-amzn-ErrorType: TooManyRequestsException` response header logged by `http.client`.

Note that `EXPORT_INTERVAL_SECONDS` controls the sleep between exports, not the connection timeout. If `TIMEOUT` is set close to `EXPORT_INTERVAL_SECONDS` and the network is slow, a timed-out request can consume the full interval — leaving no gap before the next attempt and producing results that are harder to interpret. Keep `TIMEOUT` well below `EXPORT_INTERVAL_SECONDS` when testing rate limiting.

---

## Test files

| File | Purpose | Expires |
|---|---|---|
| `amazon-root-ca1.pem` | The self-signed Amazon Root CA 1 that anchors the telemetry endpoint's certificate chain. Use with `CERTIFICATE_FILE` to confirm correct trust chain validation. | 2038-01-17 (root CA expiry) |
| `wrong-issuer-ca.pem` | A structurally valid self-signed CA certificate that was not used to issue the endpoint's server certificate. Use with `CERTIFICATE_FILE` to simulate a misconfigured truststore. | N/A |

### Generating amazon-root-ca1.pem

`CERTIFICATE_FILE` acts as a CA trust bundle — it should contain **only trusted root CA certificates**, not the full chain the server presents during the TLS handshake. The server sends its own intermediates; only the self-signed root that anchors them is needed here.

Extract the Amazon Root CA 1 from the UBI 9 / RHEL 9 system CA bundle:

```bash
awk '/Amazon Root CA 1/{found=1} found && /-----BEGIN CERTIFICATE-----/{p=1} p{print} found && /-----END CERTIFICATE-----/{exit}' \
  /etc/pki/tls/certs/ca-bundle.crt > amazon-root-ca1.pem
```

To confirm it is self-signed (subject should equal issuer) before using it:

```bash
openssl x509 -in amazon-root-ca1.pem -noout -subject -issuer
```

This file only needs to be regenerated if Amazon rotates their root CA, which is not expected before 2038.

### Generating wrong-issuer-ca.pem

This generates a fresh self-signed CA certificate that has no relationship to the telemetry endpoint's certificate chain:

```bash
openssl req -x509 -newkey rsa:2048 \
  -keyout /dev/null \
  -out wrong-issuer-ca.pem \
  -days 3650 -nodes \
  -subj "/CN=WrongIssuerCA"
```
