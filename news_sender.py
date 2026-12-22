import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from telegram_media import send_telegram_image


TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
TELEGRAM_THREAD_ID = os.environ.get("TELEGRAM_THREAD_ID")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
ORICON_START_INDEX = int(os.environ.get("ORICON_START_INDEX", "1"))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    )
}

SITE_DOMAINS = {
    "bubka": ("idol-culture.jp",),
    "entameclip": ("entameclip.com",),
    "mdpr": ("mdpr.jp",),
    "nikkansports": ("nikkansports.com",),
    "oricon": ("oricon.co.jp",),
}


def select_site(news_url):
    parsed = urlparse(news_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("NEWS_URL must be a complete HTTP or HTTPS URL.")

    hostname = parsed.hostname.lower().rstrip(".")
    for site, domains in SITE_DOMAINS.items():
        if any(hostname == domain or hostname.endswith(f".{domain}") for domain in domains):
            return site

    raise ValueError(f"Unsupported news site: {hostname}")


def fetch_soup(url, headers=None):
    response = requests.get(url, headers=headers or HEADERS, timeout=30)
    response.raise_for_status()
    return BeautifulSoup(response.text, "lxml")


def largest_srcset_url(srcset):
    candidates = []
    for item in srcset.split(","):
        parts = item.strip().split()
        if not parts:
            continue
        descriptor = parts[1] if len(parts) > 1 else ""
        width = (
            int(descriptor[:-1])
            if descriptor.endswith("w") and descriptor[:-1].isdigit()
            else 0
        )
        candidates.append((width, parts[0]))
    return max(candidates)[1] if candidates else None


def get_bubka_images(news_url):
    parsed = urlparse(news_url)
    if "/short_entry/" in parsed.path:
        news_url = parsed._replace(
            path=parsed.path.replace("/short_entry/", "/")
        ).geturl()

    soup = fetch_soup(news_url)
    article = soup.find("article")
    content = article.select_one(".entrybody") if article else None
    content = (
        content
        or article
        or soup.find("div", class_="article")
        or soup.find("main")
        or soup
    )

    image_urls = []
    seen = set()
    for image in content.find_all("img"):
        src = largest_srcset_url(image.get("srcset", ""))
        if not src:
            for attribute in ("data-src", "data-original", "data-lazy-src", "src"):
                src = image.get(attribute)
                if src:
                    break
        if not src:
            continue

        image_url = urljoin(news_url, src)
        parsed_image = urlparse(image_url)
        path_lower = parsed_image.path.lower()
        if parsed_image.scheme not in ("http", "https"):
            continue
        if any(word in path_lower for word in ("logo", "icon", "avatar", "banner", "advert", "tracking")):
            continue
        if not path_lower.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")):
            continue

        image_url = parsed_image._replace(query="", fragment="").geturl()
        if image_url not in seen:
            seen.add(image_url)
            image_urls.append((image_url, news_url))
    return image_urls


def is_entameclip_image_available(image_url):
    try:
        with requests.get(
            image_url, headers=HEADERS, timeout=30, stream=True
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get(
                "content-type", ""
            ).split(";")[0].lower()
            return content_type.startswith("image/") or (
                content_type == "application/octet-stream"
            )
    except requests.RequestException as exc:
        print(f"Entameclip image variant unavailable: {image_url}: {exc}")
        return False


def resolve_entameclip_image_url(image_url):
    parsed_image_url = urlparse(image_url)
    if (
        parsed_image_url.hostname != "cdn.entameclip.com"
        or not parsed_image_url.path.lower().endswith(".webp")
    ):
        return image_url

    original_path = re.sub(
        r"-\d+x\d+(?=\.webp$)",
        "",
        parsed_image_url.path,
        flags=re.IGNORECASE,
    )
    for extension in (".png", ".jpg"):
        candidate_path = re.sub(
            r"\.webp$",
            extension,
            original_path,
            flags=re.IGNORECASE,
        )
        candidate_url = parsed_image_url._replace(
            path=candidate_path
        ).geturl()
        if is_entameclip_image_available(candidate_url):
            return candidate_url

    return parsed_image_url._replace(path=original_path).geturl()


def get_entameclip_images(news_url):
    soup = fetch_soup(news_url)
    content = soup.select_one("article .post_content")
    if content is None:
        content = soup.find("article") or soup.find("main")
    if content is None:
        raise RuntimeError("Entameclip article content not found.")

    image_urls = []
    seen = set()
    for image in content.select("figure.wp-block-image img"):
        src = image.get("src") or largest_srcset_url(image.get("srcset", ""))
        if not src:
            continue
        image_url = urljoin(news_url, src)
        image_url = resolve_entameclip_image_url(image_url)
        if image_url not in seen:
            seen.add(image_url)
            image_urls.append((image_url, news_url))
    return image_urls


def get_mdpr_images(news_url):
    headers = {"User-Agent": "curl/8.5.0"}
    soup = fetch_soup(news_url, headers)
    photo_link = soup.find("a", class_="c-image__image")
    if not photo_link or not photo_link.get("href"):
        raise RuntimeError("Model Press first photo link not found.")

    photo_path = urlparse(urljoin(news_url, photo_link["href"])).path
    photo_id = photo_path.rstrip("/").split("/")[-1]
    if not photo_id.isdigit():
        raise RuntimeError("Model Press photo link did not contain a photo ID.")
    photo_url = f"https://mdpr.jp/photo/detail/{photo_id}"

    soup = fetch_soup(photo_url, headers)
    image_urls = []
    for selector in ("div.pg-photo__body img", "ol.pg-photo__webImageList img"):
        for image in soup.select(selector):
            src = image.get("src", "")
            if src and "protect" not in src:
                parsed_image = urlparse(src)
                image_url = parsed_image._replace(query="quality=100").geturl()
                image_urls.append((image_url, photo_url))
    return image_urls


def get_nikkansports_images(news_url):
    soup = fetch_soup(news_url)
    article_id = Path(urlparse(news_url).path).stem
    if not article_id.isdigit():
        raise ValueError("Provide a Nikkansports article URL ending in its numeric ID.")

    photo_pattern = re.compile(
        rf"^/entertainment/photonews/photonews_nsInc_{re.escape(article_id)}-(\d+)\.html$"
    )
    photo_pages = {}
    for anchor in soup.find_all("a", href=True):
        match = photo_pattern.match(urlparse(anchor["href"]).path)
        if match:
            photo_pages[int(match.group(1))] = urljoin(news_url, anchor["href"])

    if not photo_pages:
        raise RuntimeError("No Nikkansports photo pages found in the article.")

    images = []
    for _, photo_url in sorted(photo_pages.items()):
        photo_soup = fetch_soup(photo_url)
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
    return images


def get_oricon_photo_pages(article_soup, news_url, news_id, start_index=1):
    photo_pattern = re.compile(
        rf"^/news/{re.escape(news_id)}/photo/(\d+)/?$"
    )
    photo_pages = {}
    for anchor in article_soup.find_all("a", href=True):
        parsed_url = urlparse(urljoin(news_url, anchor["href"]))
        hostname = (parsed_url.hostname or "").lower()
        if hostname != "oricon.co.jp" and not hostname.endswith(".oricon.co.jp"):
            continue
        match = photo_pattern.match(parsed_url.path)
        if not match:
            continue
        index = int(match.group(1))
        if index >= start_index:
            photo_pages[index] = (
                f"https://www.oricon.co.jp/news/{news_id}/photo/{index}/"
            )
    return [photo_pages[index] for index in sorted(photo_pages)]


def get_oricon_images(news_url):
    article_match = re.search(r"/news/(\d+)(?:/|$)", urlparse(news_url).path)
    if not article_match:
        raise ValueError("Provide an ORICON news URL containing /news/{id}/.")
    news_id = article_match.group(1)
    headers = {
        **HEADERS,
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    }
    article_soup = fetch_soup(news_url, headers)
    photo_pages = get_oricon_photo_pages(
        article_soup, news_url, news_id, ORICON_START_INDEX
    )
    if not photo_pages:
        raise RuntimeError(f"No ORICON photo-page links found in {news_url}")

    image_pattern = re.compile(r"^https://contents\.oricon\.co\.jp/upimg/news/")
    images = []

    for index, photo_url in enumerate(photo_pages):
        response = requests.get(photo_url, headers=headers, timeout=30)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "lxml")
        title = soup.title.get_text(strip=True) if soup.title else ""
        if "該当するページが見つかりません" in title:
            raise RuntimeError(f"ORICON photo page was not found: {photo_url}")

        image_url = next(
            (
                image["src"].strip()
                for image in soup.find_all("img", src=True)
                if image_pattern.match(image["src"].strip())
            ),
            None,
        )
        if not image_url:
            raise RuntimeError(f"No ORICON image found at {photo_url}")

        images.append((image_url, photo_url))
        if index < len(photo_pages) - 1:
            time.sleep(15)

    return images


IMAGE_PARSERS = {
    "bubka": get_bubka_images,
    "entameclip": get_entameclip_images,
    "mdpr": get_mdpr_images,
    "nikkansports": get_nikkansports_images,
    "oricon": get_oricon_images,
}


def send_telegram_message(text):
    api_url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
    }
    if TELEGRAM_THREAD_ID:
        payload["message_thread_id"] = TELEGRAM_THREAD_ID

    response = requests.post(api_url, data=payload, timeout=30)
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")
    time.sleep(1)


def main(news_url=None):
    if not TELEGRAM_CHAT_ID or not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Set TELEGRAM_CHAT_ID and TELEGRAM_BOT_TOKEN.")
    news_url = (news_url or os.environ.get("NEWS_URL", "")).strip()
    if not news_url:
        raise ValueError("Provide NEWS_URL.")

    site = select_site(news_url)
    print(f"Sending news URL: {news_url}", flush=True)
    send_telegram_message(news_url)

    images = IMAGE_PARSERS[site](news_url)
    if not images:
        raise RuntimeError(f"No article images found for {site}.")

    total = len(images)
    for index, (image_url, page_url) in enumerate(images, start=1):
        print(
            f"Sending image URL {index}/{total}: {image_url} "
            f"(news URL: {news_url})",
            flush=True,
        )
        if not send_telegram_image(
            image_url,
            page_url,
            index,
            total,
            TELEGRAM_CHAT_ID,
            TELEGRAM_BOT_TOKEN,
            TELEGRAM_THREAD_ID,
            referer=page_url,
        ):
            raise RuntimeError(f"Failed to send image: {image_url}")


if __name__ == "__main__":
    main()
