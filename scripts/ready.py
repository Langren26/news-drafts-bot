import os, json, time
from pathlib import Path
import yaml, requests

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STATE.mkdir(exist_ok=True)
CFG = yaml.safe_load((ROOT / "config.yaml").read_text())
TTL_SECONDS = int(CFG.get("approval_ttl_hours", 48)) * 3600

def load(name, default):
    p = STATE / name
    return json.loads(p.read_text()) if p.exists() else default

def save(name, data):
    (STATE / name).write_text(json.dumps(data, indent=2, ensure_ascii=False))

def tg(method, payload):
    return requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/{method}",
        json=payload, timeout=30,
    ).json()

def main():
    drafts = load("drafts.json", [])
    now = int(time.time())

    for d in drafts:
        if d["status"] == "pending" and now - d["created_at"] > TTL_SECONDS:
            d["status"] = "expired"
    save("drafts.json", drafts)

    offset = load("tg_offset.json", {"offset": 0})["offset"]
    r = requests.get(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/getUpdates",
        params={"offset": offset, "timeout": 0}, timeout=30,
    )
    updates = r.json().get("result", [])
    if not updates:
        print("no updates")
        return

    by_id = {d["id"]: d for d in drafts}

    for u in updates:
        offset = max(offset, u["update_id"] + 1)
        cq = u.get("callback_query")
        if not cq:
            continue
        data = cq.get("data", "")
        if ":" not in data:
            continue
        action, did = data.split(":", 1)
        d = by_id.get(did)
        if d and d["status"] == "pending":
            d["status"] = "approved" if action == "approve" else "rejected"
            d["decided_at"] = int(time.time())
            if action == "approve":
                tg("sendMessage", {
                    "chat_id": os.environ["TELEGRAM_CHAT_ID"],
                    "text": d["text"],
                    "disable_web_page_preview": True,
                })
        tg("answerCallbackQuery", {"callback_query_id": cq["id"], "text": action})

    save("drafts.json", drafts)
    save("tg_offset.json", {"offset": offset})
    print("done")

if __name__ == "__main__":
    main()
