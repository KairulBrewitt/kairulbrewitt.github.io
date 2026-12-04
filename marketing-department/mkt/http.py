"""One HTTP helper for every connector (stdlib only), with retry on 429/5xx.

Tests swap TRANSPORT for a fake so request shapes can be checked offline.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid


class HTTPError(Exception):
    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} from {url}: {body[:600]}")
        self.status, self.body, self.url = status, body, url


class Response:
    def __init__(self, status: int, headers: dict, content: bytes):
        self.status, self.headers, self.content = status, headers, content

    def json(self):
        if not self.content:
            return {}
        return json.loads(self.content)

    def header(self, name: str, default=None):
        return self.headers.get(name.lower(), default)


def _urllib_transport(method, url, headers, body, timeout, opener=None):
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with (opener.open(req, timeout=timeout) if opener else urllib.request.urlopen(req, timeout=timeout)) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, e.read()


TRANSPORT = None  # tests: callable(method, url, headers, body, timeout) -> (status, headers, bytes)


def multipart(fields: dict, files: dict) -> tuple[bytes, str]:
    """files: {field: (filename, bytes, content_type)}"""
    boundary = uuid.uuid4().hex
    parts = []
    for name, val in (fields or {}).items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{val}\r\n'.encode())
    for name, (filename, content, ctype) in files.items():
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode() + content + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def send(method: str, url: str, *, params=None, headers=None, json_body=None, form=None, data=None,
         files=None, timeout=60, retries=3, opener=None) -> Response:
    headers = dict(headers or {})
    headers.setdefault("User-Agent", "mkt/1.0 (+one-person-marketing-department)")
    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(clean, doseq=True)
    body = None
    if json_body is not None:
        body = json.dumps(json_body).encode()
        headers.setdefault("Content-Type", "application/json")
    elif files is not None:
        body, ctype = multipart(form or {}, files)
        headers["Content-Type"] = ctype
    elif form is not None:
        body = urllib.parse.urlencode(form, doseq=True).encode()
        headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif data is not None:
        body = data
    transport = TRANSPORT or (lambda m, u, h, b, t: _urllib_transport(m, u, h, b, t, opener))
    status, rh, content = 0, {}, b""
    for attempt in range(retries + 1):
        status, rh, content = transport(method, url, headers, body, timeout)
        if status in (429, 500, 502, 503, 504) and attempt < retries:
            try:
                wait = float(rh.get("retry-after", 0)) or 2 ** attempt
            except ValueError:
                wait = 2 ** attempt
            time.sleep(min(wait, 30))
            continue
        break
    if status >= 400:
        raise HTTPError(status, content.decode("utf-8", "replace"), url.split("?")[0])
    return Response(status, rh, content)


def request(method: str, url: str, **kw):
    """Send and decode: JSON when possible, else text."""
    resp = send(method, url, **kw)
    if not resp.content:
        return {}
    try:
        return resp.json()
    except ValueError:
        return resp.content.decode("utf-8", "replace")


def download(url: str, dest, headers=None, timeout=300):
    resp = send("GET", url, headers=headers, timeout=timeout)
    with open(dest, "wb") as fh:
        fh.write(resp.content)
    return dest
