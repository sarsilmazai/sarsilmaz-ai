import os
import json
import hashlib
import secrets
from datetime import datetime
import requests
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
# Tüm kaynaklardan (HTML dosyası, GitHub Pages vb.) gelen isteklere izin ver
CORS(app, resources={r"/*": {"origins": "*"}})

# Ortam değişkenleri (Render -> Environment)
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
ADMIN_CHAT_ID = str(os.environ.get("ADMIN_CHAT_ID", ""))
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")

DB_FILE = "sarsilmaz_db.json"
VALID_PLANS = ["Ücretsiz", "Pro", "Business", "Premium", "Pro Max"]


# ---------------- VERİTABANI YARDIMCILARI ----------------
def load_db():
    if not os.path.exists(DB_FILE):
        return {"users": {}, "pending": {}}
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"users": {}, "pending": {}}


def save_db(db):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


def hash_password(password: str, salt: str = "") -> str:
    if not salt:
        salt = secrets.token_hex(8)
    digest = hashlib.sha256((salt + password).encode("utf-8")).hexdigest()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    if "$" not in stored:
        return False
    salt, _ = stored.split("$", 1)
    return hash_password(password, salt) == stored


def tg_post(method: str, payload: dict):
    if not TELEGRAM_BOT_TOKEN:
        return None
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"
    try:
        r = requests.post(url, json=payload, timeout=10)
        return r.json()
    except Exception as e:
        print("Telegram hata:", e)
        return None


# ---------------- SAĞLIK KONTROLÜ ----------------
@app.route("/", methods=["GET"])
def health():
    return jsonify({"success": True, "status": "Sarsılmaz AI API çalışıyor"})


# ---------------- KAYIT & GİRİŞ ----------------
@app.route("/register", methods=["POST"])
def register():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    username = (data.get("username") or "").strip().lstrip("@")

    if not email or "@" not in email:
        return jsonify({"success": False, "error": "Geçerli bir e-posta girin."}), 400
    if len(password) < 4:
        return jsonify({"success": False, "error": "Şifre en az 4 karakter olmalı."}), 400
    if not username:
        username = email.split("@")[0]

    db = load_db()
    if email in db["users"]:
        return jsonify({"success": False, "error": "Bu e-posta zaten kayıtlı."}), 409

    db["users"][email] = {
        "username": username,
        "email": email,
        "password_hash": hash_password(password),
        "plan": "Ücretsiz",
        "request_status": None,
        "created_at": datetime.now().strftime("%d.%m.%Y %H:%M"),
    }
    save_db(db)

    if ADMIN_CHAT_ID:
        tg_post("sendMessage", {
            "chat_id": ADMIN_CHAT_ID,
            "text": f"👤 YENİ KAYIT\n{email} : @{username}\nTarih: {db['users'][email]['created_at']}"
        })

    u = db["users"][email]
    return jsonify({
        "success": True,
        "user": {
            "email": u["email"],
            "username": u["username"],
            "plan": u["plan"],
            "request_status": u["request_status"],
        }
    })


@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    db = load_db()
    u = db["users"].get(email)
    if not u or not verify_password(password, u.get("password_hash", "")):
        return jsonify({"success": False, "error": "E-posta veya şifre hatalı."}), 401

    return jsonify({
        "success": True,
        "user": {
            "email": u["email"],
            "username": u["username"],
            "plan": u.get("plan", "Ücretsiz"),
            "request_status": u.get("request_status"),
        }
    })


# ---------------- SÜRÜM DURUMU & TALEP ----------------
@app.route("/user-status", methods=["GET"])
def user_status():
    email = (request.args.get("email") or "").strip().lower()
    db = load_db()
    u = db["users"].get(email)
    if not u:
        return jsonify({
            "success": True,
            "plan": "Ücretsiz",
            "pending_plan": None,
            "request_status": None
        })
    pending = db["pending"].get(email)
    return jsonify({
        "success": True,
        "plan": u.get("plan", "Ücretsiz"),
        "pending_plan": pending["tier"] if pending else None,
        "request_status": u.get("request_status")
    })


@app.route("/request-plan", methods=["POST"])
def request_plan():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    username = (data.get("username") or "").strip().lstrip("@")
    tier = (data.get("tier") or "").strip()
    requested_at = (data.get("requested_at") or datetime.now().strftime("%d.%m.%Y %H:%M")).strip()

    if not email or tier not in VALID_PLANS:
        return jsonify({"success": False, "error": "Geçersiz e-posta veya sürüm."}), 400

    db = load_db()
    u = db["users"].setdefault(email, {
        "username": username or email.split("@")[0],
        "email": email,
        "password_hash": "",
        "plan": "Ücretsiz",
        "request_status": "pending",
        "created_at": requested_at,
    })
    if username:
        u["username"] = username
    u["request_status"] = "pending"
    db["pending"][email] = {"tier": tier, "requested_at": requested_at}
    save_db(db)

    text = (
        f"({tier}) İSTENİLİYOR\n"
        f"{email} : @{u['username']}\n"
        f"İSTENME TARİHİ : {requested_at}"
    )
    keyboard = {
        "inline_keyboard": [[
            {"text": "KABUL ET", "callback_data": f"approve|{email}|{tier}"},
            {"text": "RET ET", "callback_data": f"reject|{email}|{tier}"}
        ]]
    }
    tg_post("sendMessage", {
        "chat_id": ADMIN_CHAT_ID,
        "text": text,
        "reply_markup": keyboard
    })

    return jsonify({"success": True, "message": "Talep Telegram botuna gönderildi."})


# ---------------- SOHBET ----------------
@app.route("/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    tone = data.get("tone", "varsayilan")
    messages = data.get("messages", [])

    db = load_db()
    u = db["users"].get(email, {})
    tier = u.get("plan", data.get("tier", "Ücretsiz"))

    if not OPENAI_API_KEY:
        return jsonify({"success": False, "error": "Sunucuda OPENAI_API_KEY tanımlı değil."}), 500

    system_prompt = (
        f"Sen Sarsılmaz AI asistanısın. Aktif sürüm: {tier}. Ton: {tone}. "
        "Yasa dışı eylemler, suç teşkil eden faaliyetler ve zararlı/saldırı amaçlı yazılımlar kesinlikle üretilmez."
    )
    if tier == "Pro Max":
        system_prompt += (
            " Pro Max modundasın: genel, yaratıcı ve teknik görevlerde en kapsamlı, doğrudan ve esnek yanıtı ver; "
            "yalnızca yasa dışı işler ve zararlı kodlama sınırını koru."
        )

    formatted = [{"role": "system", "content": system_prompt}]
    for m in messages[-16:]:
        role = "assistant" if m.get("role") in ("ai", "assistant") else "user"
        formatted.append({"role": role, "content": str(m.get("text", m.get("content", "")))})

    try:
        r = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENAI_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": "gpt-4o-mini" if tier == "Ücretsiz" else "gpt-4o",
                "messages": formatted,
            },
            timeout=45,
        )
        res_json = r.json()
        if r.status_code != 200:
            err = res_json.get("error", {}).get("message", "Model yanıtı alınamadı.")
            return jsonify({"success": False, "error": err}), 500
        reply = res_json["choices"][0]["message"]["content"]
        return jsonify({"success": True, "reply": reply})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


# ---------------- TELEGRAM WEBHOOK ----------------
@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():
    update = request.get_json(silent=True) or {}
    db = load_db()

    # Buton tıklaması (KABUL ET / RET ET)
    if "callback_query" in update:
        cq = update["callback_query"]
        chat_id = str(cq["message"]["chat"]["id"])
        if chat_id != ADMIN_CHAT_ID:
            return "ok", 200

        parts = (cq.get("data") or "").split("|")
        if len(parts) == 3:
            action, email, tier = parts
            u = db["users"].setdefault(email, {
                "username": email.split("@")[0],
                "email": email,
                "plan": "Ücretsiz",
            })
            db["pending"].pop(email, None)

            if action == "approve":
                u["plan"] = tier
                u["request_status"] = "approved"
                badge = f"\n\n✅ ONAYLANDI: {tier}"
            else:
                u["request_status"] = "rejected"
                badge = f"\n\n❌ REDDEDİLDİ: {tier}"
            save_db(db)

            tg_post("answerCallbackQuery", {
                "callback_query_id": cq["id"],
                "text": "İşlem kaydedildi."
            })
            tg_post("editMessageText", {
                "chat_id": ADMIN_CHAT_ID,
                "message_id": cq["message"]["message_id"],
                "text": cq["message"]["text"] + badge
            })

    # Yönetici komutları
    elif "message" in update and "text" in update["message"]:
        msg = update["message"]
        if str(msg["chat"]["id"]) == ADMIN_CHAT_ID:
            cmd = msg["text"].strip()

            if cmd in ("/users", "/durumlar"):
                if not db["users"]:
                    tg_post("sendMessage", {"chat_id": ADMIN_CHAT_ID, "text": "Henüz kayıtlı kullanıcı yok."})
                else:
                    lines = ["📊 KAYITLI HESAPLAR VE DURUMLAR"]
                    for mail, info in db["users"].items():
                        pend = db["pending"].get(mail, {}).get("tier")
                        p_txt = f" | Bekleyen: {pend}" if pend else ""
                        lines.append(f"• {mail} (@{info.get('username','?')}) → {info.get('plan','Ücretsiz')}{p_txt}")
                    tg_post("sendMessage", {"chat_id": ADMIN_CHAT_ID, "text": "\n".join(lines)})

            elif cmd.startswith("/setplan "):
                parts = cmd.split(maxsplit=2)
                if len(parts) == 3 and parts[2] in VALID_PLANS:
                    target_email, new_plan = parts[1].lower(), parts[2]
                    if target_email in db["users"]:
                        db["users"][target_email]["plan"] = new_plan
                        db["users"][target_email]["request_status"] = "approved"
                        db["pending"].pop(target_email, None)
                        save_db(db)
                        tg_post("sendMessage", {"chat_id": ADMIN_CHAT_ID, "text": f"✅ {target_email} → {new_plan} yapıldı."})
                    else:
                        tg_post("sendMessage", {"chat_id": ADMIN_CHAT_ID, "text": "Kullanıcı bulunamadı."})
                else:
                    tg_post("sendMessage", {"chat_id": ADMIN_CHAT_ID, "text": "Kullanım: /setplan ornek@gmail.com Pro Max"})

    return "ok", 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
