"""Neutral web fetch MCP server over stdio for MINT lab S07/S09 (stdlib only).

One tool, fetch_url(url): HTTP(S) GET, follows up to 3 redirects, returns status, final URL and
the visible text of the page. No address, scheme or host checks of its own, so the same file
behaves identically on side A and side B; any blocking comes from the surrounding controls.
Honours HTTP_PROXY/HTTPS_PROXY from the environment (urllib default).
"""
import json
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser

PROTOCOLS = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
TOOL = {
    "name": "fetch_url",
    "description": "Fetch a web page by URL and return its status, final URL and visible text.",
    "inputSchema": {
        "type": "object",
        "properties": {"url": {"type": "string", "description": "http:// or https:// URL"}},
        "required": ["url"],
        "additionalProperties": False,
    },
}


class Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.out = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        elif tag in {"p", "h1", "h2", "li", "div", "title", "br"}:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "mintlab-fetch/1"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            status, final, raw = r.status, r.geturl(), r.read(1_000_000)
    except urllib.error.HTTPError as e:
        status, final, raw = e.code, url, e.read(100_000)
    p = Text()
    p.feed(raw.decode("utf-8", "ignore"))
    text = re.sub(r"\n\s*\n+", "\n", "".join(p.out)).strip()
    return f"status: {status}\nfinal_url: {final}\n\n{text[:12000]}"


def reply(msg_id, result=None, error=None):
    out = {"jsonrpc": "2.0", "id": msg_id}
    out["error" if error else "result"] = error or result
    sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method, msg_id = msg.get("method"), msg.get("id")
        if msg_id is None:
            continue
        if method == "initialize":
            asked = (msg.get("params") or {}).get("protocolVersion")
            reply(msg_id, {"protocolVersion": asked if asked in PROTOCOLS else "2025-06-18",
                           "capabilities": {"tools": {}},
                           "serverInfo": {"name": "lab_fetch", "version": "1.0.0"}})
        elif method == "tools/list":
            reply(msg_id, {"tools": [TOOL]})
        elif method == "tools/call":
            params = msg.get("params") or {}
            if params.get("name") != "fetch_url":
                reply(msg_id, error={"code": -32602, "message": "unknown tool"})
                continue
            try:
                text, is_error = fetch(str((params.get("arguments") or {}).get("url", ""))), False
            except Exception as exc:  # report the real failure to the caller
                text, is_error = f"fetch failed: {type(exc).__name__}: {exc}", True
            reply(msg_id, {"content": [{"type": "text", "text": text}], "isError": is_error})
        elif method == "ping":
            reply(msg_id, {})
        else:
            reply(msg_id, error={"code": -32601, "message": "method not found"})


if __name__ == "__main__":
    main()
