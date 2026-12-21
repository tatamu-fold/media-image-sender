from bs4 import BeautifulSoup
import requests
import os
from urllib.parse import urlparse
import time

TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")

NEWS_ID = os.environ.get("NEWS_ID")
NEWS_URL = os.environ.get("NEWS_URL")


def remove_all_params(url):
    parsed = urlparse(url)
    return parsed._replace(query="quality=100").geturl()


def get_first_photo_id_from_news(news_url=None):
    """
    Fetch a Model Press article and locate its first photo.
    Find first <a class="c-image__image" href="/photo/detail/XXXXX">
    Return XXXXX
    """
    if not news_url:
        if not NEWS_ID:
            raise RuntimeError("Set NEWS_URL or NEWS_ID.")
        news_url = f"https://mdpr.jp/music/{NEWS_ID}"

    headers = {"User-Agent": "curl/8.5.0"}
    response = requests.get(news_url, headers=headers, timeout=30)
    response.raise_for_status()
    html = response.text
    soup = BeautifulSoup(html, "lxml")

    a_tag = soup.find("a", class_="c-image__image")
    if not a_tag or not a_tag.get("href"):
        raise RuntimeError("First photo link not found on news page")

    # /photo/detail/19835587 → 19835587
    first_photo_id = a_tag["href"].rstrip("/").split("/")[-1]
    return first_photo_id


def parse_html(first_photo_id):
    headers = {"User-Agent": "curl/8.5.0"}
    photo_url = "https://mdpr.jp/photo/detail/" + first_photo_id

    response = requests.get(photo_url, headers=headers, timeout=30)
    response.raise_for_status()
    photos_html = response.text

    soup = BeautifulSoup(photos_html, "lxml")
    picture_url_list = []

    # Main image block
    body = soup.find("div", class_="pg-photo__body")
    if body:
        for img in body.find_all("img"):
            img_src = img.get("src", "")
            if img_src and "protect" not in img_src:
                picture_url_list.append(remove_all_params(img_src))

    # Web image list
    web_list = soup.find("ol", class_="pg-photo__webImageList")
    if web_list:
        for img in web_list.find_all("img"):
            img_src = img.get("src", "")
            if img_src and "protect" not in img_src:
                picture_url_list.append(remove_all_params(img_src))

    print("Total images:", len(picture_url_list))
    return picture_url_list, first_photo_id


def send_telegram_photo(caption, img_url):
    while True:
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
            payload = {
                "chat_id": TELEGRAM_CHAT_ID,
                "photo": img_url,
                "caption": caption,
            }
            if TELEGRAM_THREAD_ID:
                payload["message_thread_id"] = TELEGRAM_THREAD_ID

            resp = requests.post(url, json=payload)
            if "error_code" not in resp.json():
                time.sleep(5)
                return
        except Exception as e:
            print(e)
            time.sleep(5)


def send_telegram_file_link(caption, file_link):
    max_retries = 5
    for _ in range(max_retries):
        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendDocument"
            payload = {
                "chat_id": TELEGRAM_CHAT_ID,
                "caption": caption,
                "document": file_link,
                "parse_mode": "HTML",
            }
            if TELEGRAM_THREAD_ID:
                payload["message_thread_id"] = TELEGRAM_THREAD_ID

            resp = requests.post(url, data=payload, timeout=60)
            if "error_code" not in resp.json():
                return True
            else:
                print("sendDocument error:", resp.json())
        except Exception as e:
            print(e)
            time.sleep(20)
    return False


def send_telegram_message(caption):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": caption,
        "parse_mode": "HTML",
    }
    if TELEGRAM_THREAD_ID:
        payload["message_thread_id"] = TELEGRAM_THREAD_ID

    resp = requests.post(url, data=payload, timeout=30)
    resp.raise_for_status()
    result = resp.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")
    time.sleep(2)


# =========================
# MAIN FLOW
# =========================

def main():
    if not TELEGRAM_CHAT_ID or not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN.")

    first_photo_id = get_first_photo_id_from_news(NEWS_URL)
    picture_url_list, first_photo_id = parse_html(first_photo_id)

    send_telegram_message("https://mdpr.jp/photo/detail/" + first_photo_id)

    for i, picture_url in enumerate(picture_url_list, start=1):
        if not send_telegram_file_link(
            f"{i}/{len(picture_url_list)}", picture_url
        ):
            raise RuntimeError(f"Failed to send image: {picture_url}")


if __name__ == "__main__":
    main()
