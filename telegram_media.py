import mimetypes
from pathlib import Path
import re
import time
from urllib.parse import urlparse

import requests


def get_image_format(response, url_path):
    content_type = response.headers.get("content-type", "").split(";")[0].lower()
    url_extension = Path(url_path).suffix.lower()

    extensions = {
        "image/jpeg": (".jpg", ".jpeg"),
        "image/png": (".png",),
        "image/webp": (".webp",),
        "image/gif": (".gif",),
        "image/avif": (".avif",),
        "image/bmp": (".bmp",),
        "image/tiff": (".tif", ".tiff"),
    }

    if content_type.startswith("image/"):
        compatible_extensions = extensions.get(content_type)
        if compatible_extensions:
            extension = (
                url_extension
                if url_extension in compatible_extensions
                else compatible_extensions[0]
            )
        else:
            extension = url_extension or ".img"
        return extension, content_type

    if content_type in ("", "application/octet-stream"):
        guessed_type, _ = mimetypes.guess_type(f"image{url_extension}")
        if guessed_type and url_extension:
            return url_extension, guessed_type

    raise RuntimeError(
        f"Expected an image from {response.url}, got {content_type or 'unknown content type'}."
    )


def build_caption(image_url, page_url, index, total=None):
    count = f"{index}/{total}" if total is not None else f"{index}/?"
    return f"{count}\n{image_url}\n{page_url}"


def send_telegram_image(
    image_url,
    page_url,
    index,
    total,
    chat_id,
    bot_token,
    thread_id=None,
    referer=None,
):
    parsed = urlparse(image_url)
    stem = Path(parsed.path).stem
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:80] or "image"
    domain = (urlparse(page_url).hostname or "image").lower()
    if domain.startswith("www."):
        domain = domain[4:]
    domain = domain.split(".", maxsplit=1)[0]
    domain = re.sub(r"[^A-Za-z0-9_-]+", "-", domain).strip("-") or "image"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        )
    }
    if referer:
        headers["Referer"] = referer

    api_url = f"https://api.telegram.org/bot{bot_token}/sendDocument"
    payload = {
        "chat_id": chat_id,
        "caption": build_caption(image_url, page_url, index, total),
    }
    if thread_id:
        payload["message_thread_id"] = thread_id

    for attempt in range(5):
        try:
            image_response = requests.get(
                image_url, headers=headers, timeout=60
            )
            image_response.raise_for_status()
            extension, content_type = get_image_format(
                image_response, parsed.path
            )
            filename = f"{domain}-{index}-{stem}{extension}"

            response = requests.post(
                api_url,
                data=payload,
                files={
                    "document": (
                        filename,
                        image_response.content,
                        content_type,
                    )
                },
                timeout=120,
            )
            response.raise_for_status()
            result = response.json()
            if not result.get("ok"):
                raise RuntimeError(f"Telegram API error: {result}")
            return True
        except (
            requests.RequestException,
            ValueError,
            RuntimeError,
        ) as exc:
            print(f"sendDocument attempt {attempt + 1}: {exc}")
            if attempt < 4:
                time.sleep(5)

    return False
