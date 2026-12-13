#!/usr/bin/env python3
"""Read-only TLS and HTTP checks for the two public CDN hostnames."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import hashlib
import http.client
import ipaddress
from pathlib import Path
import re
import shutil
import socket
import ssl
import subprocess
import sys

ROOT = "wangjinghong.com"
WWW = "www." + ROOT
CST = dt.timezone(dt.timedelta(hours=8))


def addresses(name):
    candidates = set()
    try:
        candidates.update(item[4][0] for item in socket.getaddrinfo(
            name, 443, type=socket.SOCK_STREAM))
    except OSError:
        pass
    if shutil.which("dig"):
        for kind in ("A", "AAAA"):
            try:
                lines = subprocess.check_output(
                    ["dig", "+short", "+time=3", "+tries=1", name, kind],
                    stderr=subprocess.DEVNULL, timeout=6, text=True)
                candidates.update(lines.splitlines())
            except (OSError, subprocess.SubprocessError):
                continue
    for address in sorted(candidates):
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            continue
        if ip.is_global and not ip.is_multicast:
            yield address


def check(target, context, expected):
    name, ip = target
    try:
        with socket.create_connection((ip, 443), timeout=8) as raw:
            with context.wrap_socket(raw, server_hostname=name) as tls:
                digest = hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
                expiry = ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])
                until = dt.datetime.fromtimestamp(expiry, CST).isoformat()
                tls.sendall(f"HEAD / HTTP/1.1\r\nHost: {name}\r\nConnection: close\r\n\r\n".encode())
                with http.client.HTTPResponse(tls) as response:
                    response.begin()
                    cdn = bool(response.getheader("Via") or response.getheader("EagleId"))
                    if name == ROOT:
                        valid = (response.status == 301 and
                                 response.getheader("Location") == f"https://{WWW}/")
                    else:
                        valid = response.status == 200
                    good = valid and cdn and (not expected or digest == expected)
                    print(name, ip, until, digest, "HTTP", response.status,
                          "CDN", cdn, "OK" if good else "FAIL")
                    return digest if good else None
    except (OSError, http.client.HTTPException, ValueError) as exc:
        print(name, ip, "FAIL", type(exc).__name__, str(exc)[:150])
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", help="expected leaf SHA-256, with or without colons")
    args = parser.parse_args()
    expected = (args.sha256 or "").replace(":", "").lower()
    if args.sha256 is not None and not re.fullmatch("[0-9a-f]{64}", expected):
        parser.error("expected a SHA-256 certificate fingerprint")
    context = ssl.create_default_context()
    if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").is_file():
        context.load_verify_locations("/etc/ssl/cert.pem")
    targets = [(host, ip) for host in (ROOT, WWW) for ip in addresses(host)]
    if {host for host, _ in targets} != {ROOT, WWW}:
        print("Missing public DNS addresses. Check DNS and proxy settings.", file=sys.stderr)
        return 2
    with ThreadPoolExecutor(max_workers=5) as executor:
        results = list(executor.map(lambda pair: check(pair, context, expected), targets))
    ok = None not in results and len(set(results)) == 1
    print("Checked", len(targets), "endpoints.", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
