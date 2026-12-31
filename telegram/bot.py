"""بوت نشر رنز في تيليجرام: ينشر عروض offers.json المرخّصة ومنشورًا يوميًا من posts.txt.

لا تكتب التوكن هنا. يُقرأ من أسرار GitHub: ‏TELEGRAM_TOKEN و TELEGRAM_CHANNEL
"""
import datetime
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SITE = "https://aas-kfh.github.io/ranz/"
FOOTER = "رنز المتطورة التجارية · رخصة فال للوساطة والتسويق 1200040559"
POST_HOUR = 17  # ساعة المنشور اليومي بتوقيت السعودية
API = os.environ.get("TELEGRAM_API", "https://api.telegram.org")
TOKEN = os.environ.get("TELEGRAM_TOKEN", "").strip()
CHANNEL = os.environ.get("TELEGRAM_CHANNEL", "").strip()
MANUAL = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
STATE_FILE = HERE / "state.json"


def call(method, **params):
    data = urllib.parse.urlencode(
        {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in params.items()}
    ).encode()
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(f"{API}/bot{TOKEN}/{method}", data, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = json.loads(e.read() or b"{}")
            wait = body.get("parameters", {}).get("retry_after")
            if e.code == 429 and wait and attempt == 1:
                time.sleep(min(int(wait), 60) + 1)
                continue
            raise RuntimeError(f"تيليجرام رفض الطلب: {body.get('description', e.code)}") from None


def num(v):
    return f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}"


def offer_text(o, phones):
    rent = o.get("purpose") == "إيجار"
    lines = [f"🏡 {o['title']}", "📍 " + " – ".join(x for x in (o.get("city"), o.get("district")) if x)]
    if o.get("area"):
        lines.append(f"📐 المساحة: {num(o['area'])} م²")
    if o.get("price"):
        price = f"{num(o['price'])} ريال" + (f" {o.get('per') or 'سنوياً'}" if rent else "")
        lines.append(f"💰 {'الإيجار' if rent else 'السعر'}: {price}" + (" (قابل للتفاوض)" if o.get("negotiable") else ""))
    else:
        lines.append("💰 السعر عند التواصل")
    if o.get("beds"):
        lines.append(f"🛏️ الغرف: {o['beds']}" + (f" · 🛁 دورات المياه: {o['baths']}" if o.get("baths") else ""))
    if o.get("street"):
        lines.append(f"🛣️ عرض الشارع: {num(o['street'])} م" + (f" · الواجهة: {o['face']}" if o.get("face") else ""))
    tail = ["", f"📑 رقم ترخيص الإعلان: {o['adLicense']}",
            "📞 " + " – ".join(o.get("phones") or phones), f"🔗 {SITE}#offer-{o['num']}", "", FOOTER]
    note = [f"⚠️ {o['note']}"] if o.get("note") else []
    desc = " ".join((o.get("desc") or "").split())
    room = 1000 - len("\n".join(lines + note + tail))
    if desc and room > 40:
        lines += ["", desc if len(desc) <= room else desc[: room - 1].rsplit(" ", 1)[0] + "…"]
    return "\n".join(lines + note + tail)


def photos(o):
    out = []
    for p in (o.get("images") or [])[:10]:
        for rel in (p, p.removeprefix("images/")):
            if (ROOT / rel).is_file():
                out.append(SITE + urllib.parse.quote(rel))
                break
    return out


def send_offer(o, phones):
    text, pics = offer_text(o, phones), photos(o)
    try:
        if len(pics) > 1:
            media = [{"type": "photo", "media": u} for u in pics]
            media[0]["caption"] = text
            return call("sendMediaGroup", chat_id=CHANNEL, media=media)
        if pics:
            return call("sendPhoto", chat_id=CHANNEL, photo=pics[0], caption=text)
    except RuntimeError as e:
        # الصور فقط هي التي تُتجاوز. أي خطأ آخر يوقف التشغيل.
        if not any(w in str(e).lower() for w in ("photo", "media", "url", "webpage", "http")):
            raise
        print("تعذّر إرسال الصور، أنشر النص فقط:", e)
    return call("sendMessage", chat_id=CHANNEL, text=text)


def main():
    if not TOKEN or not CHANNEL:
        sys.exit("أضف TELEGRAM_TOKEN و TELEGRAM_CHANNEL في أسرار المستودع أولًا.")
    now = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=3)
    today = now.date().isoformat()
    state = {"offers": [], "next_post": 0, "last_post_day": ""}
    if STATE_FILE.is_file():
        state.update(json.loads(STATE_FILE.read_text("utf-8")))

    def save():
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", "utf-8")

    data = json.loads((ROOT / "offers.json").read_text("utf-8"))
    visible = [o for o in data.get("offers", []) if o.get("visible") is not False]
    skipped = [o["num"] for o in visible if not str(o.get("adLicense") or "").strip()]
    if skipped:
        print("عروض لم تُنشر لأنها بلا رقم ترخيص إعلان:", sorted(skipped))
    ready = sorted((o for o in visible if o["num"] not in skipped and o["num"] not in state["offers"]),
                   key=lambda o: o["num"])

    sent = False
    if not ready:  # نُشرت كل العروض: ابدأ الدورة من جديد
        ready = sorted((o for o in visible if o["num"] not in skipped), key=lambda o: o["num"])
        state["offers"] = []
    if ready:  # عرض واحد في كل تشغيل حتى لا تنزعج القناة
        send_offer(ready[0], data.get("phones") or [])
        state["offers"].append(ready[0]["num"])
        save()
        sent = True
        print("نُشر العرض رقم", ready[0]["num"], "· المتبقي", len(ready) - 1)

    posts = [p.strip() for p in (HERE / "posts.txt").read_text("utf-8").split("=====") if p.strip()]
    due = now.hour >= POST_HOUR and state["last_post_day"] != today
    if posts and (due or (MANUAL and not sent)):
        i = state["next_post"] % len(posts)
        call("sendMessage", chat_id=CHANNEL, text=f"{posts[i]}\n\n{FOOTER}")
        state.update(next_post=i + 1, last_post_day=today)
        save()
        sent = True
        print("نُشر المنشور رقم", i + 1)
    if not sent:
        print("لا يوجد جديد للنشر الآن.")


if __name__ == "__main__":
    main()
