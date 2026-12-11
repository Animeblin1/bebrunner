#!/usr/bin/env python3

import re
import sys
from pathlib import Path

LINE = re.compile(r"^(socks5h?|http)://(?:([^@/]+)@)?([0-9.]+):(\d+)/?$")


def pac_entry(match: re.Match) -> str:
    scheme, creds, host, port = match.groups()
    if scheme.startswith("socks5"):
        if creds:
            return ""
        return f"SOCKS5 {host}:{port}"
    if creds:
        return f"PROXY {creds}@{host}:{port}"
    return f"PROXY {host}:{port}"


def main() -> int:
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "elite.txt")
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "docs/proxy.pac")
    entries = []
    for line in src.read_text().splitlines():
        match = LINE.match(line.strip())
        if not match:
            continue
        entry = pac_entry(match)
        if entry:
            entries.append(entry)
    entries = sorted(set(entries))

    body = ",\n  ".join(f'"{entry}"' for entry in entries)
    pac = f"""function FindProxyForURL(url, host) {{
  var POOL = [
  {body}
  ];
  if (POOL.length === 0) return "DIRECT";
  if (isPlainHostName(host) || shExpMatch(host, "*.local")) return "DIRECT";
  var h = 0;
  for (var i = 0; i < host.length; i++) h = (h * 31 + host.charCodeAt(i)) % 1000003;
  return POOL[h % POOL.length] + "; DIRECT";
}}
"""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(pac)
    print(f"pac: {len(entries)} proxies -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
