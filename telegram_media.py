from io import BytesIO
from pathlib import Path
import re
import time
from urllib.parse import urlparse

from PIL import Image, ImageOps
import requests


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
    filename = f"oricon-{index}-{stem}.jpg"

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

            with Image.open(BytesIO(image_response.content)) as source:
                image = ImageOps.exif_transpose(source)
                if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                    rgba = image.convert("RGBA")
                    rgb = Image.new("RGB", rgba.size, "white")
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    rgb = image.convert("RGB")

                image_data = BytesIO()
                rgb.save(image_data, format="JPEG", quality=92, optimize=True)

            response = requests.post(
                api_url,
                data=payload,
                files={
                    "document": (
                        filename,
                        image_data.getvalue(),
                        "image/jpeg",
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
            OSError,
            ValueError,
            RuntimeError,
        ) as exc:
            print(f"sendDocument attempt {attempt + 1}: {exc}")
            if attempt < 4:
                time.sleep(5)

    return False
