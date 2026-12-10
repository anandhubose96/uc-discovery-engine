"""Collect public complaints about Urban Company from consumercomplaints.in
(public listing pages, no login required).
"""
import json
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

OUT_PATH = Path(__file__).resolve().parent.parent / "data" / "raw" / "consumer_complaints.jsonl"
LIST_URL = "https://www.consumercomplaints.in/urban-company-b115885"
HEADERS = {"User-Agent": "research-script/1.0 (educational project)"}
MAX_PAGES = 30


def collect() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen_ids = set()
    collected = 0

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for page in range(1, MAX_PAGES + 1):
            params = {} if page == 1 else {"page": page}
            resp = requests.get(LIST_URL, params=params, headers=HEADERS, timeout=20)
            if resp.status_code != 200:
                break
            soup = BeautifulSoup(resp.text, "lxml")
            boxes = soup.select(".complaint-box")
            if not boxes:
                break
            new_on_page = 0
            for box in boxes:
                box_id = box.get("id")
                if not box_id or box_id in seen_ids:
                    continue
                seen_ids.add(box_id)
                title_el = box.select_one(".complaint-box__title")
                text_el = box.select_one(".complaint-box__text")
                date_el = box.select_one(".author-box__date")
                if not text_el:
                    continue
                record = {
                    "source": "consumer_complaints",
                    "id": box_id,
                    "title": title_el.get_text(strip=True) if title_el else None,
                    "text": text_el.get_text(strip=True),
                    "date": date_el.get_text(strip=True) if date_el else None,
                    "url": f"{LIST_URL}#{box_id}",
                }
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
                collected += 1
                new_on_page += 1
            if new_on_page == 0:
                break
            time.sleep(1.5)

    return collected


if __name__ == "__main__":
    n = collect()
    print(f"Collected {n} consumer complaints -> {OUT_PATH}")
