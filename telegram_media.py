from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlparse

import requests


def convert_to_jpeg(image_data):
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-f",
        "image2",
        "-vcodec",
        "mjpeg",
        "-q:v",
        "2",
        "pipe:1",
    ]
    try:
        result = subprocess.run(
            command,
            input=image_data,
            capture_output=True,
            check=True,
            timeout=60,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("ffmpeg is required to convert images to JPEG.") from exc
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        error = getattr(exc, "stderr", b"")
        detail = error.decode("utf-8", errors="replace")[-500:]
        raise RuntimeError(f"Image-to-JPEG conversion failed: {detail}") from exc
    return result.stdout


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
            jpeg_data = convert_to_jpeg(image_response.content)

            response = requests.post(
                api_url,
                data=payload,
                files={
                    "document": (
                        filename,
                        jpeg_data,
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
            ValueError,
            RuntimeError,
        ) as exc:
            print(f"sendDocument attempt {attempt + 1}: {exc}")
            if attempt < 4:
                time.sleep(5)

    return False
