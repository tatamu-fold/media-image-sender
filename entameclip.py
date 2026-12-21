from bs4 import BeautifulSoup
import os
import random
import requests
import time
from urllib.parse import urljoin

from telegram_media import send_telegram_image

TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
NEWS_INPUT = os.environ.get("NEWS_INPUT")
NEWS_URL = os.environ.get("NEWS_URL")
NEWS_ID = os.environ.get("NEWS_ID")
DEFAULT_NEWS_URL = "https://entameclip.com/news/498497/"


def resolve_news_url(news_input=None):
    value = (news_input or NEWS_INPUT or NEWS_URL or NEWS_ID or "").strip()
    if not value:
        return DEFAULT_NEWS_URL
    if value.startswith(("http://", "https://")):
        return value
    return f"https://entameclip.com/news/{value.strip('/')}/"


def parse_html(news_url=None):
    news_url = resolve_news_url(news_url)
    headers = {"User-Agent": "Mozilla/5.0"}
    response = requests.get(news_url, headers=headers, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "lxml")

    content = soup.select_one("article .post_content")
    if content is None:
        content = soup.find("article") or soup.find("main")
    if content is None:
        raise RuntimeError("Article content not found")

    picture_url_list = []
    seen = set()
    for img in content.select("figure.wp-block-image img"):
        src = img.get("src")
        if not src:
            srcset = img.get("srcset", "")
            choices = []
            for candidate in srcset.split(","):
                parts = candidate.strip().split()
                if parts:
                    descriptor = parts[1] if len(parts) > 1 else ""
                    width = (
                        int(descriptor[:-1])
                        if descriptor.endswith("w") and descriptor[:-1].isdigit()
                        else 0
                    )
                    choices.append((width, parts[0]))
            if choices:
                src = max(choices)[1]
        if not src:
            continue

        image_url = urljoin(news_url, src)
        if image_url not in seen:
            seen.add(image_url)
            picture_url_list.append(image_url)

    if not picture_url_list:
        raise RuntimeError("No article images found")

    print("Article:", news_url)
    print("Total images:", len(picture_url_list))
    return picture_url_list


def main():
    if not TELEGRAM_CHAT_ID or not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN.")

    news_url = resolve_news_url()
    picture_url_list = parse_html(news_url)
    for i, picture_url in enumerate(picture_url_list, start=1):
        if not send_telegram_image(
            picture_url,
            news_url,
            i,
            len(picture_url_list),
            TELEGRAM_CHAT_ID,
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_THREAD_ID,
            referer=news_url,
        ):
            raise RuntimeError(f"Failed to send image: {picture_url}")
        if i < len(picture_url_list):
            time.sleep(random.uniform(2, 5))


if __name__ == "__main__":
    main()
