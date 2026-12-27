import os, json, uuid, time
from pathlib import Path
import yaml, feedparser, requests

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STATE.mkdir(exist_ok=True)
CFG = yaml.safe_load((ROOT / "config.yaml").read_text())

def load(name, default):
    p = STATE / name
    return json.loads(p.read_text()) if p.exists() else default

def save(name, data):
    (STATE / name).write_text(json.dumps(data, indent=2, ensure_ascii=False))

def fetch_items(seen_urls):
    items = []
    for url in CFG["sources"]:
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            print(f"feed failed {url}: {e}")
            continue
        if not feed.entries:
            print(f"feed empty or unreachable: {url}")
            continue
        for entry in feed.entries[:5]:
            link = entry.get("link", "")
            if not link or link in seen_urls:
                continue
            items.append({
                "title": entry.get("title", ""),
                "summary": (entry.get("summary", "") or "")[:600],
                "link": link,
                "published": entry.get("published", ""),
                "source": feed.feed.get("title", url),
            })
    return items

def call_llm(items):
    n = CFG["drafts_per_run"]
    prompt = CFG["prompt"].replace("{n}", str(n))
    r = requests.post(
        "https://api.deepseek.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}"},
        json={
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(items, ensure_ascii=False)},
            ],
            "temperature": 0.3,
            "max_tokens": 600,
        },
        timeout=180,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]

def parse_drafts(raw):
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        raw = raw[4:] if raw.startswith("json") else raw
    try:
        data = json.loads(raw)
    except Exception as e:
        print(f"could not parse model output: {e}\n{raw[:500]}")
        return []
    return data if isinstance(data, list) else []

def tg_send(text, draft_id):
    kb = {"inline_keyboard": [[
        {"text": "Approve", "callback_data": f"approve:{draft_id}"},
        {"text": "Reject",  "callback_data": f"reject:{draft_id}"},
    ]]}
    requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
        json={
            "chat_id": os.environ["TELEGRAM_CHAT_ID"],
            "text": text,
            "reply_markup": kb,
            "disable_web_page_preview": True,
        },
        timeout=30,
    ).raise_for_status()

def main():
    seen = load("seen.json", [])
    items = fetch_items(set(seen))
    print(f"fetched {len(items)} new items")
    if not items:
        return

    drafts = parse_drafts(call_llm(items))
    store = load("drafts.json", [])
    now = int(time.time())

    for d in drafts:
        text = (d.get("text") or "").strip()
        if not text:
            continue
        did = uuid.uuid4().hex[:10]
        record = {
            "id": did,
            "text": text[:270],
            "sources": d.get("sources", []),
            "confidence": d.get("confidence", "low"),
            "status": "pending",
            "created_at": now,
        }
        store.append(record)

        sources = "\n".join(f"- {s}" for s in record["sources"]) or "- (no sources)"
        msg = (
            f"Draft [{record['confidence']}]\n\n"
            f"{record['text']}\n\n"
            f"Sources:\n{sources}"
        )
        try:
            tg_send(msg, did)
            print(f"sent draft {did}")
        except Exception as e:
            print(f"failed to send draft {did}: {e}")

    if len(store) > 200:
        store = store[-200:]
    save("drafts.json", store)

    seen_updated = seen + [i["link"] for i in items if i.get("link")]
    if len(seen_updated) > 3000:
        seen_updated = seen_updated[-3000:]
    save("seen.json", seen_updated)

if __name__ == "__main__":
    main()
