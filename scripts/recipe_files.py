"""Shared helpers: reading/changing recipe front matter and saving photos."""

from __future__ import annotations

import io
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

IMAGE_DIR = Path("assets/images/recipes")
MAX_IMAGE_WIDTH = 1200
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Safari/605.1.15"
)
_EXTENSIONS = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "image/gif": ".gif", "image/avif": ".avif",
}


# --------------------------------------------------------------------------
# Front matter
# --------------------------------------------------------------------------

def yaml_value(value) -> str:
    # JSON strings and lists are valid YAML and handle any quoting safely.
    return json.dumps(value, ensure_ascii=False)


def split_front(text: str) -> tuple[str, str]:
    """Return (front matter without the --- lines, rest of the file)."""
    if not text.startswith("---\n"):
        raise ValueError("file has no front matter")
    end = text.index("\n---\n", 3)
    return text[4:end], text[end + 5:]


def get_field(text: str, key: str):
    front, _ = split_front(text)
    match = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", front, re.MULTILINE)
    if not match:
        return None
    raw = re.sub(r"\s+#.*$", "", match.group(1)).strip()  # drop "  # comment"
    if raw.startswith(('"', "[")):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return raw.strip('"')
    if raw.startswith("'") and raw.endswith("'"):
        return raw[1:-1]
    return {"true": True, "false": False, "": None}.get(raw.lower(), raw)


def set_field(text: str, key: str, value: str) -> str:
    """Set `key: value` (value already formatted as YAML) in the front matter."""
    front, rest = split_front(text)
    line = f"{key}: {value}"
    pattern = re.compile(rf"^{re.escape(key)}:.*$", re.MULTILINE)
    if pattern.search(front):
        front = pattern.sub(lambda _: line, front, count=1)
    else:
        front = front.rstrip("\n") + "\n" + line
    return f"---\n{front}\n---\n{rest}"


# --------------------------------------------------------------------------
# Issue forms
# --------------------------------------------------------------------------

def form_fields(body: str) -> dict[str, str]:
    """Turn '### Heading\\n\\nvalue' sections of an issue form into a dict."""
    fields: dict[str, str] = {}
    for match in re.finditer(r"^###\s+(.+?)\s*\n(.*?)(?=^###\s|\Z)", body or "", re.MULTILINE | re.DOTALL):
        value = match.group(2).strip()
        fields[match.group(1).strip().lower()] = "" if value == "_No response_" else value
    return fields


# --------------------------------------------------------------------------
# Photos
# --------------------------------------------------------------------------

ARCHIVE_RETRY_WAITS = (10, 30)  # seconds


def _download(url: str, referer: str | None, user_agent: str = USER_AGENT) -> tuple[bytes, str]:
    """Download a photo; if the site blocks scripts, try as a browser, then the archive."""
    headers = {"User-Agent": user_agent, "Accept": "image/avif,image/webp,image/*,*/*;q=0.8"}
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read(), (response.headers.get_content_type() or "")
    except urllib.error.HTTPError as err:
        if err.code not in (401, 403, 406, 429, 451, 503):
            raise
        first_error = err
    try:
        from curl_cffi import requests as browser

        response = browser.get(url, impersonate="chrome", timeout=30,
                               headers={"Referer": referer} if referer else None)
        if response.status_code < 400:
            return response.content, response.headers.get("content-type", "").split(";")[0]
    except Exception:  # curl_cffi missing or failed: try the archive
        pass
    archived = urllib.request.Request(f"https://web.archive.org/web/2im_/{url}",
                                      headers={"User-Agent": user_agent})
    for wait in (*ARCHIVE_RETRY_WAITS, None):  # the Archive refuses bursts of requests
        try:
            with urllib.request.urlopen(archived, timeout=30) as response:
                return response.read(), (response.headers.get_content_type() or "")
        except urllib.error.HTTPError as err:
            if wait is None or err.code not in (429, 503):
                raise first_error from None
        except (urllib.error.URLError, TimeoutError):
            if wait is None:
                raise first_error from None
        time.sleep(wait)
    raise first_error


def _free_path(folder: Path, stem: str, ext: str) -> Path:
    path = folder / f"{stem}{ext}"
    n = 2
    while path.exists():
        path = folder / f"{stem}-{n}{ext}"
        n += 1
    return path


def save_image(url: str, stem: str, referer: str | None = None, folder: Path = IMAGE_DIR,
               user_agent: str = USER_AGENT) -> str | None:
    """Download a photo into the repo, shrunk to a sensible size.

    Returns the site path (e.g. "/assets/images/recipes/poha.jpg"),
    or None if the photo couldn't be downloaded.
    """
    try:
        data, content_type = _download(url, referer, user_agent)
    except (urllib.error.URLError, TimeoutError, ValueError) as err:
        print(f"::warning::Couldn't download photo {url}: {err}", file=sys.stderr)
        return None

    folder.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image, ImageOps  # optional: resize when available

        image = Image.open(io.BytesIO(data))
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            background = Image.new("RGB", image.size, (255, 255, 255))
            rgba = image.convert("RGBA")
            background.paste(rgba, mask=rgba.split()[-1])
            image = background
        if image.width > MAX_IMAGE_WIDTH:
            height = round(image.height * MAX_IMAGE_WIDTH / image.width)
            image = image.resize((MAX_IMAGE_WIDTH, height), Image.LANCZOS)
        path = _free_path(folder, stem, ".jpg")
        image.save(path, "JPEG", quality=82, optimize=True, progressive=True)
    except Exception as err:  # Pillow missing or unknown format: keep the original file
        if not isinstance(err, ImportError):
            print(f"::warning::Couldn't resize photo ({err}); saving it as-is.", file=sys.stderr)
        ext = _EXTENSIONS.get(content_type) or (Path(url.split("?")[0]).suffix.lower() or ".jpg")
        if ext not in _EXTENSIONS.values():
            ext = ".jpg"
        path = _free_path(folder, stem, ext)
        path.write_bytes(data)
    return "/" + path.as_posix()
