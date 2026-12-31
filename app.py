import os
import time
import random
import hmac
import hashlib
import requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# ---------- Ortam değişkenleri ----------
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "")
INFERWAY_API_KEY = os.environ.get("INFERWAY_API_KEY", "")
INFERWAY_BASE_URL = os.environ.get("INFERWAY_BASE_URL", "https://api.inferway.ai/v1")
INFERWAY_MODEL = os.environ.get("INFERWAY_MODEL", "qwen/qwen4-35b-a3b-uncensored")
SECRET_KEY = os.environ.get("OTP_SECRET", "sarsilmaz-ai-gizli-anahtar-2024")

# Telegram
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_ADMIN_CHAT_ID = os.environ.get("TELEGRAM_ADMIN_CHAT_ID", "")

# SMS (Twilio örneği; başka sağlayıcı kullanacaksan değiştir)
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")

USERS = {}

# ---------- OTP token (bellekte tutmaz) ----------
def generate_token(email, code, expires):
    payload = f"{email}|{code}|{expires}"
    sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{code}|{expires}|{sig}"

def verify_token(email, user_code, token):
    if not token:
        return True, "OK"
    try:
        code, expires, sig = token.split("|")
        expires = int(expires)
    except Exception:
        return False, "Geçersiz kod"
    if time.time() > expires:
        return False, "Kodun süresi doldu"
    if user_code != code:
        return False, "Kod hatalı"
    payload = f"{email}|{code}|{expires}"
    expected_sig = hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return False, "Kod doğrulanamadı"
    return True, "OK"

# ---------- E-posta (Brevo) ----------
def send_email_brevo(to_email, code):
    if not BREVO_API_KEY or not SENDER_EMAIL:
        print("[MAIL] Brevo anahtarı veya gönderen e-posta eksik!", flush=True)
        return False
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "api-key": BREVO_API_KEY,
    }
    payload = {
        "sender": {"name": "Sarsılmaz AI", "email": SENDER_EMAIL},
        "to": [{"email": to_email}],
        "subject": "Sarsılmaz AI Doğrulama Kodunuz",
        "htmlContent": f"""
        <div style="font-family:Arial,sans-serif;padding:24px;">
          <h2 style="color:#e13b4e;">Sarsılmaz AI</h2>
          <p>Doğrulama kodunuz:</p>
          <h1 style="letter-spacing:8px;">{code}</h1>
          <p>Bu kod 10 dakika geçerlidir.</p>
        </div>
        """,
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=20)
        print(f"[MAIL] Brevo status: {r.status_code}", flush=True)
        return r.status_code in (200, 201)
    except Exception as e:
        print(f"[MAIL] Hata: {e}", flush=True)
        return False

# ---------- SMS (Twilio) ----------
def send_sms_twilio(to_phone, code):
    if not TWILIO_ACCOUNT_SID or not TWILIO_AUTH_TOKEN or not TWILIO_FROM_NUMBER:
        print("[SMS] Twilio ayarları eksik!", flush=True)
        return False
    url = f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_ACCOUNT_SID}/Messages.json"
    data = {
        "From": TWILIO_FROM_NUMBER,
        "To": to_phone,
        "Body": f"Sarsılmaz AI doğrulama kodunuz: {code}",
    }
    try:
        r = requests.post(url, data=data, auth=(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN), timeout=20)
        print(f"[SMS] Twilio status: {r.status_code}", flush=True)
        return r.status_code in (200, 201)
    except Exception as e:
        print(f"[SMS] Hata: {e}", flush=True)
        return False

# ---------- Telegram ----------
def send_telegram_message(chat_id, text):
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": chat_id, "text": text}, timeout=15)
        return r.status_code == 200
    except Exception as e:
        print(f"[TELEGRAM] Hata: {e}", flush=True)
        return False

@app.route("/telegram/webhook", methods=["POST"])
def telegram_webhook():
    data = request.get_json(silent=True) or {}
    message = data.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    text = message.get("text") or ""
    if chat_id and text:
        if text.startswith("/start"):
            send_telegram_message(chat_id, "Merhaba! Sarsılmaz AI botuna hoş geldin. Chat ID'n: " + str(chat_id))
        else:
            send_telegram_message(chat_id, f"Mesajını aldım: {text}")
    return jsonify({"ok": True})

# ---------- E-posta doğrulama ----------
@app.route("/send-code", methods=["POST"])
@app.route("/send-otp", methods=["POST"])
def send_code():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or data.get("mail") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"success": False, "error": "Geçersiz e-posta"}), 400

    code = str(random.randint(100000, 999999))
    expires = int(time.time()) + 600
    token = generate_token(email, code, expires)

    print(f"[OTP-EMAIL] {email} -> kod: {code}", flush=True)
    ok = send_email_brevo(email, code)
    if not ok:
        return jsonify({"success": False, "error": "Mail gönderilemedi"}), 500
    return jsonify({"success": True, "token": token})

@app.route("/send-sms-code", methods=["POST"])
def send_sms_code():
    data = request.get_json(silent=True) or {}
    phone = (data.get("phone") or "").strip()
    email = (data.get("email") or phone or "").strip().lower()
    if not phone:
        return jsonify({"success": False, "error": "Geçersiz telefon"}), 400

    code = str(random.randint(100000, 999999))
    expires = int(time.time()) + 600
    token = generate_token(email, code, expires)

    print(f"[OTP-SMS] {phone} -> kod: {code}", flush=True)
    ok = send_sms_twilio(phone, code)
    if not ok:
        return jsonify({"success": False, "error": "SMS gönderilemedi"}), 500
    return jsonify({"success": True, "token": token})

@app.route("/verify-code", methods=["POST"])
@app.route("/verify-otp", methods=["POST"])
def verify_code():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or data.get("mail") or "").strip().lower()
    code = (data.get("code") or data.get("otp") or "").strip()
    token = data.get("token") or ""
    username = data.get("username") or data.get("name") or ""
    password = data.get("password") or ""

    ok, msg = verify_token(email, code, token)
    if not ok:
        return jsonify({"success": False, "error": msg}), 400

    USERS[email] = {"username": username, "password": password, "email": email}
    return jsonify({"success": True})

# ---------- Giriş ----------
@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    user = USERS.get(email)
    if not user or user["password"] != password:
        return jsonify({"success": False, "error": "E-posta veya şifre hatalı"}), 401
    return jsonify({"success": True, "user": {"email": email, "username": user["username"]}})

# ---------- Sohbet proxy ----------
@app.route("/chat", methods=["POST"])
def chat_proxy():
    data = request.get_json(silent=True) or {}
    messages = data.get("messages", [])
    model = data.get("model") or INFERWAY_MODEL

    if not INFERWAY_API_KEY:
        return jsonify({"success": False, "error": "Inferway API anahtarı eksik"}), 500

    try:
        r = requests.post(
            f"{INFERWAY_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {INFERWAY_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": messages,
                "stream": False,
            },
            timeout=90,
        )
        result = r.json()

        if isinstance(result, dict) and result.get("error"):
            return jsonify({"success": False, "error": str(result["error"])}), 200

        reply = ""
        if isinstance(result, dict) and result.get("choices"):
            msg = result["choices"][0].get("message", {})
            reply = msg.get("content", "")

        return jsonify({
            "success": True,
            "reply": reply,
            "content": reply,
            "message": {"content": reply},
            "choices": [{"message": {"content": reply}}],
        })
    except Exception as e:
        print(f"[CHAT] Hata: {e}", flush=True)
        return jsonify({"success": False, "error": str(e)}), 500

# ---------- Sağlık & statik ----------
@app.route("/health")
def health():
    return jsonify({"status": "ok"})

@app.route("/")
def index():
    return send_from_directory(".", "sarsilmaz_ai.html")

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
