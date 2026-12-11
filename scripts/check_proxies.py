#!/usr/bin/env python3

from __future__ import annotations

import argparse
import asyncio
import hashlib
import ipaddress
import json
import os
import random
import re
import sys
import time
from pathlib import Path

import aiohttp
from aiohttp_socks import ProxyConnector

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) bebrunner/2.0"}
SCHEME = re.compile(r"^(socks5h?|socks4|https?)://(?:([^@/\s]+)@)?([0-9]{1,3}(?:\.[0-9]{1,3}){3}):(\d{2,5})/?$")
CREDS = re.compile(r"^([^@:\s]+):([^@:\s]+)@([0-9]{1,3}(?:\.[0-9]{1,3}){3}):(\d{2,5})$")
BARE = re.compile(r"^([0-9]{1,3}(?:\.[0-9]{1,3}){3}):(\d{2,5})$")
FALLBACK = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})\b")

LEAK = (
    "x-forwarded-for",
    "x-real-ip",
    "forwarded",
    "via",
    "proxy-connection",
    "client-ip",
    "x-client-ip",
    "x-proxy-id",
    "proxy-agent",
    "x-proxyuser-ip",
)

ANON_TARGETS = (
    "http://httpbin.org/headers",
    "https://httpbin.org/headers",
    "https://httpbingo.org/headers",
)

TLS_TARGETS = (
    "https://api.ipify.org",
    "https://icanhazip.com",
    "https://ifconfig.me/ip",
)

GEO_URL = "http://ip-api.com/json/?fields=status,countryCode,query"


def log(message: str) -> None:
    print(message, flush=True)


def source_label(url: str) -> str:
    host = url.split("//", 1)[-1].split("/", 1)[0]
    return f"{host}#{hashlib.sha256(url.encode()).hexdigest()[:8]}"


def parse_line(line: str):
    line = line.split("|")[0].strip()
    if not line or line.startswith("#"):
        return None
    match = SCHEME.match(line)
    if match:
        proto, creds, ip, port = match.groups()
        if proto.startswith("socks"):
            return creds, ip, int(port)
        return None
    match = CREDS.match(line)
    if match:
        return f"{match.group(1)}:{match.group(2)}", match.group(3), int(match.group(4))
    match = BARE.match(line)
    if match:
        return None, match.group(1), int(match.group(2))
    match = FALLBACK.search(line)
    if match:
        return None, match.group(1), int(match.group(2))
    return None


def normalize(entry):
    if not entry:
        return None
    _, _, port = entry
    if not 0 < port <= 65535:
        return None
    return entry


def parse_payload(text: str):
    stripped = text.lstrip()
    if stripped.startswith(("{", "[")):
        return parse_json_payload(stripped)
    out = []
    for line in text.splitlines():
        entry = normalize(parse_line(line))
        if entry:
            out.append(entry)
    return out


def parse_json_payload(text: str):
    try:
        data = json.loads(text)
    except ValueError:
        return []
    rows = []
    if isinstance(data, dict):
        for key in ("data", "proxies", "results"):
            if isinstance(data.get(key), list):
                rows = data[key]
                break
    elif isinstance(data, list):
        rows = data
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ip = str(row.get("ip") or row.get("host") or row.get("address") or "")
        port = row.get("port")
        if not ip or not port:
            continue
        try:
            port = int(port)
        except (TypeError, ValueError):
            continue
        entry = normalize((None, ip, port))
        if entry:
            out.append(entry)
    return out


async def fetch(session: aiohttp.ClientSession, sem: asyncio.Semaphore, url: str):
    async with sem:
        for _ in range(2):
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                    if resp.status == 200:
                        return url, await resp.text(errors="replace")
            except (aiohttp.ClientError, asyncio.TimeoutError):
                await asyncio.sleep(1)
    return url, ""


async def tcp_open(sem: asyncio.Semaphore, entry):
    _, ip, port = entry
    async with sem:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), 2)
            writer.close()
            return entry
        except (OSError, asyncio.TimeoutError, OverflowError, ValueError):
            return None


async def tunnel_get(sem: asyncio.Semaphore, entry, url: str, timeout: float = 10.0):
    creds, ip, port = entry
    auth = ""
    if creds and ":" in creds:
        user, _, password = creds.partition(":")
        auth = f"{user}:{password}@"
    proxy_url = f"socks5://{auth}{ip}:{port}"
    async with sem:
        try:
            connector = ProxyConnector.from_url(proxy_url, rdns=True)
            async with aiohttp.ClientSession(
                connector=connector,
                timeout=aiohttp.ClientTimeout(total=timeout, connect=timeout),
            ) as session:
                async with session.get(url, headers=UA) as resp:
                    if resp.status != 200:
                        return None
                    body = await resp.text(errors="replace")
        except Exception:
            return None
    return body, proxy_url


async def probe_anon(sem: asyncio.Semaphore, item):
    proxy_url, _ = item
    async with sem:
        for endpoint in ANON_TARGETS:
            try:
                connector = ProxyConnector.from_url(proxy_url, rdns=True)
                async with aiohttp.ClientSession(
                    connector=connector,
                    timeout=aiohttp.ClientTimeout(total=6, connect=5),
                ) as session:
                    async with session.get(endpoint, headers=UA) as resp:
                        if resp.status != 200:
                            continue
                        data = await resp.json(content_type=None)
            except Exception:
                continue
            headers = {str(k).lower(): str(v) for k, v in (data.get("headers") or {}).items()}
            if any(name in headers for name in LEAK):
                return "leak", proxy_url
            return "elite", proxy_url
    return "fetch_fail", proxy_url


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="elite.txt")
    parser.add_argument("--stock-out", default="raw.txt")
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--fetch-concurrency", type=int, default=12)
    parser.add_argument("--tcp-concurrency", type=int, default=3000)
    parser.add_argument("--probe-concurrency", type=int, default=1000)
    parser.add_argument("--anon-concurrency", type=int, default=400)
    parser.add_argument("--tls-concurrency", type=int, default=300)
    parser.add_argument("--max-candidates", type=int, default=250000)
    parser.add_argument("--source-cap", type=int, default=20000)
    parser.add_argument("--shard-index", type=int, default=0)
    parser.add_argument("--shard-count", type=int, default=1)
    parser.add_argument("--seed-url", default="https://animeblin1.github.io/bebrunner/elite.txt")
    parser.add_argument("--extra-file", default="")
    args = parser.parse_args()

    sources = [line.strip() for line in (os.environ.get("SOURCES") or "").splitlines() if line.strip()]
    if not sources:
        log("SOURCES is empty, add feed URLs to the Actions secret named SOURCES")
        return 1

    shard = max(0, min(args.shard_index, args.shard_count - 1))
    mine = [url for i, url in enumerate(sources) if i % args.shard_count == shard]
    started = time.monotonic()
    log(f"shard {shard}/{args.shard_count}, {len(mine)} feeds")

    connector = aiohttp.TCPConnector(limit=0, ttl_dns_cache=300)
    async with aiohttp.ClientSession(connector=connector, headers=UA) as session:
        fetch_sem = asyncio.Semaphore(args.fetch_concurrency)
        results = await asyncio.gather(*(fetch(session, fetch_sem, url) for url in mine))

        candidates = {}
        for url, text in results:
            parsed = parse_payload(text)
            if args.source_cap and len(parsed) > args.source_cap:
                parsed = random.sample(parsed, args.source_cap)
            log(f"  {source_label(url)}: {len(parsed)}")
            for entry in parsed:
                candidates.setdefault((entry[1], entry[2]), entry)

        if args.seed_url:
            _, seed_text = await fetch(session, fetch_sem, args.seed_url)
            seeded = 0
            for entry in parse_payload(seed_text):
                if (entry[1], entry[2]) not in candidates:
                    candidates[(entry[1], entry[2])] = entry
                    seeded += 1
            if seeded:
                log(f"  seed: {seeded} known good proxies re-queued")

        if args.extra_file:
            for extra_name in args.extra_file.split(","):
                extra_path = Path(extra_name.strip())
                if not extra_path.exists():
                    continue
                extra = parse_payload(extra_path.read_text(errors="replace"))
                added = 0
                for entry in extra:
                    if (entry[1], entry[2]) not in candidates:
                        candidates[(entry[1], entry[2])] = entry
                        added += 1
                if added:
                    log(f"  extra: {added} candidates from {extra_path.name}")

        todo = list(candidates.values())
        if len(todo) > args.max_candidates:
            todo = random.sample(todo, args.max_candidates)
        log(f"candidates {len(todo)} ({time.monotonic() - started:.0f}s)")

        tcp_sem = asyncio.Semaphore(args.tcp_concurrency)
        live = [entry for entry in await asyncio.gather(*(tcp_open(tcp_sem, e) for e in todo)) if entry]
        log(f"tcp {len(live)}/{len(todo)} ({time.monotonic() - started:.0f}s)")

        probe_sem = asyncio.Semaphore(args.probe_concurrency)
        tls_sem = asyncio.Semaphore(args.tls_concurrency)

        async def geo_gate(entry):
            row = await tunnel_get(probe_sem, entry, GEO_URL, 10)
            if not row:
                return None
            body, proxy_url = row
            try:
                data = json.loads(body)
            except ValueError:
                return None
            if not isinstance(data, dict):
                return None
            if data.get("status") != "success":
                return None
            if (data.get("countryCode") or "").upper() != "US":
                return None
            exit_ip = data.get("query") or ""
            if not exit_ip:
                return None
            return entry, exit_ip, proxy_url

        gated = [row for row in await asyncio.gather(*(geo_gate(e) for e in live)) if row]
        log(f"tunnel+US {len(gated)}/{len(live)} ({time.monotonic() - started:.0f}s)")

        async def tls_gate(item):
            entry, exit_ip, proxy_url = item
            async with tls_sem:
                for target in TLS_TARGETS:
                    row = await tunnel_get(probe_sem, entry, target, 15)
                    if not row:
                        continue
                    body, _ = row
                    try:
                        ipaddress.ip_address(body.strip())
                    except ValueError:
                        continue
                    return proxy_url, exit_ip
            return None

        us_rows = [row for row in await asyncio.gather(*(tls_gate(i) for i in gated)) if row]
        log(f"tls {len(us_rows)}/{len(gated)} ({time.monotonic() - started:.0f}s)")

        anon_sem = asyncio.Semaphore(args.anon_concurrency)
        verdicts = await asyncio.gather(*(probe_anon(anon_sem, row) for row in us_rows))
        elite = sorted(uri for kind, uri in verdicts if kind == "elite")
        stock = sorted(
            f"{uri} elite" if kind == "elite" else f"{uri} standard" for kind, uri in verdicts
        )
        reasons = {}
        for kind, _ in verdicts:
            reasons[kind] = reasons.get(kind, 0) + 1
    log(f"anonymity {len(elite)} elite of {len(us_rows)}, raw {len(stock)}, {reasons}")

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(elite[: args.limit])
    out_path.write_text(body + ("\n" if body else ""))

    stock_path = Path(args.stock_out)
    stock_path.parent.mkdir(parents=True, exist_ok=True)
    stock_body = "\n".join(stock[: args.limit])
    stock_path.write_text(stock_body + ("\n" if stock_body else ""))
    log(f"wrote {min(len(elite), args.limit)} to {out_path} and {min(len(stock), args.limit)} labelled rows to {stock_path} in {time.monotonic() - started:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
