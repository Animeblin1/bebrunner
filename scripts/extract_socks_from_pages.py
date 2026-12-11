#!/usr/bin/env python3

import asyncio
import re
import sys
from pathlib import Path

import aiohttp

IPPORT = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3}):(\d{2,5})\b")
SOCKS_SCHEME = re.compile(r"(?m)^\s*(socks5h?|socks4)://(\S+)$", re.MULTILINE)
TG_LINK = re.compile(r"https?://t\.me/(?:proxy|socks)\?([^\"'\s<>]+)")

CHANNELS = (
    "proxy_mtp",
    "proxy_telegramt",
    "meta_mtproxy",
    "proxyListFree",
    "NekoRayVPN",
    "ProxyMTProto",
    "mtpro_xyz",
    "mtprx",
    "proxy_pub",
    "proxymtp",
    "tgsocks",
    "mtproxy_lists",
    "proxy_mtm",
)

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}


def query_params(query: str):
    params = {}
    for chunk in query.split("&"):
        if "=" in chunk:
            key, _, value = chunk.partition("=")
            params[key.strip().lower()] = value.strip()
    return params


def decode_host(server: str) -> str:
    return server.replace("%2E", ".").replace("%20", "").replace(" ", "")


async def fetch(session: aiohttp.ClientSession, sem: asyncio.Semaphore, url: str):
    async with sem:
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=20), headers=UA) as resp:
                if resp.status != 200:
                    return url, ""
                return url, await resp.text(errors="replace")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return url, ""


def collect(body: str):
    socks = set()
    for match in SOCKS_SCHEME.finditer(body):
        socks.add(f"socks5://{match.group(2).rstrip('/')}")
    for query in TG_LINK.findall(body):
        params = query_params(query)
        server = decode_host(params.get("server", ""))
        port = params.get("port", "")
        if IPPORT.fullmatch(f"{server}:{port}"):
            socks.add(f"socks5://{server}:{port}")
    for ip, port in IPPORT.findall(body):
        if not 1 <= int(port) <= 65535:
            continue
        if all(int(octet) <= 255 for octet in ip.split(".")):
            socks.add(f"socks5://{ip}:{port}")
    return socks


async def main() -> int:
    out_path = sys.argv[1] if len(sys.argv) > 1 else "tg_socks.txt"
    connector = aiohttp.TCPConnector(limit=20, ssl=False)
    sem = asyncio.Semaphore(8)
    async with aiohttp.ClientSession(connector=connector) as session:
        urls = [f"https://t.me/s/{name}" for name in CHANNELS]
        results = await asyncio.gather(*(fetch(session, sem, url) for url in urls))

    candidates = set()
    for url, body in results:
        name = url.rsplit("/", 1)[-1]
        found = collect(body) if body else set()
        candidates |= found
        print(f"  {name}: {len(found)}")

    out = Path(out_path)
    out.write_text("\n".join(sorted(candidates)) + ("\n" if candidates else ""))
    print(f"wrote {len(candidates)} candidates to {out}")
    return 0 if candidates else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
