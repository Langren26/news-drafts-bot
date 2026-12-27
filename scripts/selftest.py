import os, sys
from pathlib import Path
import yaml, feedparser, requests

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config.yaml").read_text())

critical_ok = True

def critical(name, fn):
    global critical_ok
    try:
        fn()
        print(f"OK  {name}")
    except Exception as e:
        critical_ok = False
        print(f"FAIL {name}: {e}")

def check_secrets():
    missing = [s for s in ("DEEPSEEK_API_KEY","TELEGRAM_BOT_TOKEN","TELEGRAM_CHAT_ID")
               if not os.environ.get(s)]
    if missing:
        raise Exception("missing secrets: " + ", ".join(missing))
critical("all 3 secrets present", check_secrets)

def check_telegram_token():
    r = requests.get(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/getMe",
        timeout=15)
    if not r.ok or not r.json().get("ok"):
        raise Exception(f"HTTP {r.status_code}: {r.text[:200]}")
critical("telegram token valid", check_telegram_token)

def check_telegram_chat():
    r = requests.post(
        f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
        json={"chat_id": os.environ["TELEGRAM_CHAT_ID"],
              "text": "verify workflow: chat reachable OK"},
        timeout=15)
    if not r.ok or not r.json().get("ok"):
        raise Exception(f"HTTP {r.status_code} — did you message the bot first?")
critical("telegram chat reachable", check_telegram_chat)

def check_deepseek():
    r = requests.post(
        "https://api.deepseek.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {os.environ['DEEPSEEK_API_KEY']}"},
        json={"model": "deepseek-chat",
              "messages": [{"role": "user", "content": "reply OK"}],
              "max_tokens": 5},
        timeout=30)
    if not r.ok:
        raise Exception(f"HTTP {r.status_code}: {r.text[:200]}")
critical("deepseek key valid", check_deepseek)

def check_feeds():
    failed, working = [], 0
    for url in CFG["sources"]:
        try:
            feed = feedparser.parse(url)
            if feed.entries:
                working += 1
            else:
                failed.append(url)
        except Exception as e:
            failed.append(f"{url} ({e})")
    if working == 0:
        raise Exception("no rss feeds reachable — check config.yaml")
    if failed:
        print(f"  WARN {len(failed)} of {len(CFG['sources'])} feeds unreachable:")
        for f in failed[:10]:
            print(f"     - {f}")
        if len(failed) > 10:
            print(f"     ... and {len(failed)-10} more")
critical("rss feeds reachable (at least one)", check_feeds)

print()
print("ALL CRITICAL CHECKS PASSED" if critical_ok else "CRITICAL CHECKS FAILED")
sys.exit(0 if critical_ok else 1)
