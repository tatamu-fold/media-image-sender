from pathlib import Path
import os
import re
import time
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import requests

from telegram_media import send_telegram_image

TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
NEWS_INPUT = os.environ.get("NEWS_INPUT")
NEWS_URL = os.environ.get("NEWS_URL")
NEWS_ID = os.environ.get("NEWS_ID")
DEFAULT_NEWS_URL = (
    "https://www.nikkansports.com/entertainment/news/"
    "202612170001076.html"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}


def resolve_news_url(news_input=None):
    value = (news_input or NEWS_INPUT or NEWS_URL or NEWS_ID or "").strip()
    if not value:
        return DEFAULT_NEWS_URL
    if value.startswith(("http://", "https://")):
        return value

    article_id = value.strip()
    if article_id.endswith(".html"):
        article_id = article_id[:-5]
    return (
        "https://www.nikkansports.com/entertainment/news/"
        f"{article_id}.html"
    )


def get_article_images(news_url):
    response = requests.get(news_url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "lxml")

    article_id = Path(urlparse(news_url).path).stem
    photo_pattern = re.compile(
        rf"^/entertainment/photonews/"
        rf"photonews_nsInc_{re.escape(article_id)}-(\d+)\.html$"
    )
    photo_pages = {}
    for anchor in soup.find_all("a", href=True):
        match = photo_pattern.match(urlparse(anchor["href"]).path)
        if match:
            photo_pages[int(match.group(1))] = urljoin(
                news_url, anchor["href"]
            )

    if not photo_pages:
        raise RuntimeError("No Nikkansports photo pages found in the article.")

    images = []
    for index, photo_url in sorted(photo_pages.items()):
        photo_response = requests.get(
            photo_url, headers=HEADERS, timeout=30
        )
        photo_response.raise_for_status()
        photo_soup = BeautifulSoup(photo_response.text, "lxml")

        image_url = None
        meta_image = photo_soup.find("meta", property="og:image")
        if meta_image and meta_image.get("content"):
            image_url = meta_image["content"]

        if not image_url:
            image = photo_soup.find(
                "img", src=re.compile(r"/news/img/.*-w\d+_\d+\.")
            )
            if image:
                image_url = image.get("src")

        if not image_url:
            raise RuntimeError(f"No full-size photo found at {photo_url}")

        images.append((urljoin(photo_url, image_url), photo_url))
        time.sleep(1)

    print("Article:", news_url)
    print("Total images:", len(images))
    return images


def send_telegram_message(text):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {"chat_id": TELEGRAM_CHAT_ID, "text": text}
    if TELEGRAM_THREAD_ID:
        payload["message_thread_id"] = TELEGRAM_THREAD_ID

    response = requests.post(url, data=payload, timeout=30)
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")


def main():
    if not TELEGRAM_CHAT_ID or not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN.")

    news_url = resolve_news_url()
    images = get_article_images(news_url)
    send_telegram_message(news_url)

    total = len(images)
    for index, (image_url, photo_url) in enumerate(images, start=1):
        if not send_telegram_image(
            image_url,
            photo_url,
            index,
            total,
            TELEGRAM_CHAT_ID,
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_THREAD_ID,
            referer=photo_url,
        ):
            raise RuntimeError(f"Failed to send image: {image_url}")


if __name__ == "__main__":
    main()
