from bs4 import BeautifulSoup
import requests
import os
import time
import re
from urllib.parse import urlparse

from telegram_media import send_telegram_image

TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")

ORICON_NEWS_ID = os.environ.get("ORICON_NEWS_ID") or os.environ.get("NEWS_ID")
ORICON_NEWS_URL = os.environ.get("NEWS_URL")
NEWS_INPUT = os.environ.get("NEWS_INPUT")
ORICON_START_INDEX = int(os.environ.get("ORICON_START_INDEX", "1"))


def send_telegram_message(text):
    while True:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
            payload = {
                "chat_id": TELEGRAM_CHAT_ID,
                "text": text,
                "parse_mode": "HTML",
            }
            if TELEGRAM_THREAD_ID is not None:
                payload["message_thread_id"] = TELEGRAM_THREAD_ID
            response = requests.post(url, data=payload, timeout=30)
            body = response.json()
            if "error_code" not in body:
                return True
            else:
                print("sendMessage error:", body)
                return False
        except Exception as e:
            print(e)
            time.sleep(1)
            pass

# ---------- STREAMING CRAWLER: find one -> send one ----------


def stream_oricon_and_send(news_id, start_index=1, polite_delay=15):
    """
    Crawl ORICON gallery starting at /news/{news_id}/photo/{start_index}/.
    For each page:
      - extract the main image URL,
      - SEND IMMEDIATELY to Telegram,
      - then follow the 'next' arrow.
    Stops if HTTP error or 'not found' title is detected.
    """
    BASE = "https://www.oricon.co.jp"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    }
    error_title = "該当するページが見つかりません | ORICON NEWS"
    img_pattern = re.compile(r"^https://contents\.oricon\.co\.jp/upimg/news/")

    url = f"{BASE}/news/{news_id}/photo/{start_index}/"
    index = start_index

    # (Optional) announce the gallery entry
    send_telegram_message(f"{BASE}/news/{news_id}/")

    while True:
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            if resp.status_code >= 400:
                print(f"Stop: HTTP {resp.status_code} at {url}")
                break

            soup = BeautifulSoup(resp.text, "lxml")

            # Stop on not-found page (even if status=200)
            title_text = soup.title.get_text(strip=True) if soup.title else ""
            if (
                title_text == error_title
                or "該当するページが見つかりません" in title_text
            ):
                print(f"Stop: Not-found page at {url}")
                break

            # Extract the main image for this page
            img_src = None
            for img in soup.find_all("img", src=True):
                src = img["src"].strip()
                if img_pattern.match(src):
                    img_src = src
                    break

            if img_src:
                ok = send_telegram_image(
                    img_src,
                    url,
                    index,
                    None,
                    TELEGRAM_CHAT_ID,
                    TELEGRAM_BOT_TOKEN,
                    TELEGRAM_THREAD_ID,
                    referer=f"{BASE}/",
                )
                if not ok:
                    print(f"Failed to send image at {url}")
                    break
                print("Sent:", img_src)
            else:
                print(f"No image found on {url} — stopping.")
                break

            # Find the next page link
            # next_a = soup.select_one("a.main_photo_next")
            # if not next_a or not next_a.get("href"):
            #     next_a = soup.find("a", class_=lambda c: c and "main_photo_next" in c)

            # if next_a and next_a.get("href"):
            #     next_href = next_a["href"]
            index += 1
            url = f"{BASE}/news/{news_id}/photo/{index}/"

            # Polite delay between page fetches (doesn't delay sending)
            if polite_delay > 0:
                time.sleep(polite_delay)
            #     continue
            # else:
            #     print("No next link — done.")
            #     break

        except Exception as e:
            print("Error:", e)
            break


def resolve_oricon_news_id(news_input=None):
    value = (
        news_input or NEWS_INPUT or ORICON_NEWS_URL or ORICON_NEWS_ID or ""
    ).strip()
    if not value:
        return "2443390"
    if value.startswith(("http://", "https://")):
        match = re.search(r"/news/(\d+)(?:/|$)", urlparse(value).path)
        if not match:
            raise RuntimeError("NEWS_URL must contain an ORICON /news/{id}/ path.")
        return match.group(1)
    news_id = value.strip("/")
    if news_id.endswith(".html"):
        news_id = news_id[:-5]
    return news_id


def main():
    if not TELEGRAM_CHAT_ID or not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN.")

    news_id = resolve_oricon_news_id()
    stream_oricon_and_send(news_id, ORICON_START_INDEX)


if __name__ == "__main__":
    main()
