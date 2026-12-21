from bs4 import BeautifulSoup
import os
import requests
import time
from urllib.parse import urljoin

TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
NEWS_URL = os.environ.get(
    "NEWS_URL", "https://entameclip.com/news/498497/"
)


def parse_html(news_url=NEWS_URL):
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


def send_telegram_file_link(caption, file_link):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "caption": caption,
        "document": file_link,
        "parse_mode": "HTML",
    }
    if TELEGRAM_THREAD_ID:
        payload["message_thread_id"] = TELEGRAM_THREAD_ID

    for attempt in range(5):
        try:
            response = requests.post(url, data=payload, timeout=60)
            response.raise_for_status()
            result = response.json()
            if result.get("ok"):
                time.sleep(2)
                return True
            raise RuntimeError(f"Telegram API error: {result}")
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            print(f"sendDocument attempt {attempt + 1}: {exc}")
            if attempt < 4:
                time.sleep(5)

    return False


def main():
    if not TELEGRAM_CHAT_ID or not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN.")

    picture_url_list = parse_html()
    for i, picture_url in enumerate(picture_url_list, start=1):
        if not send_telegram_file_link(
            f"{i}/{len(picture_url_list)}", picture_url
        ):
            raise RuntimeError(f"Failed to send image: {picture_url}")


if __name__ == "__main__":
    main()
