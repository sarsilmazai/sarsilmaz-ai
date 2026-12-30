import os
import time
import random
import requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

OTP_STORE = {}

BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "")
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "")

def generate_otp():
    return str(random.randint(100000, 999999))

def send_email_brevo(to_email, code):
    if not BREVO_API_KEY or not SENDER_EMAIL:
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
          <h2 style="color:#6d4fe8;">Sarsılmaz AI</h2>
          <p>Doğrulama kodunuz:</p>
          <h1 style="letter-spacing:8px;color:#111;">{code}</h1>
          <p>Bu kod 10 dakika boyunca geçerlidir.</p>
        </div>
        """,
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=20)
        return r.status_code in (200, 201)
    except Exception:
        return False

def _send_logic():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or data.get("mail") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"success": False, "ok": False, "error": "Geçersiz e-posta"}), 400

    code = generate_otp()
    OTP_STORE[email] = {
        "code": code,
        "expires": time.time() + 600,
        "attempts": 0,
    }
    ok = send_email_brevo(email, code)
    if not ok:
        return jsonify({"success": False, "ok": False, "error": "Mail gönderilemedi"}), 500
    return jsonify({"success": True, "ok": True, "message": "Kod gönderildi"})

def _verify_logic():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or data.get("mail") or "").strip().lower()
    code = (data.get("code") or data.get("otp") or "").strip()

    rec = OTP_STORE.get(email)
    if not rec:
        return jsonify({"success": False, "ok": False, "error": "Kod bulunamadı"}), 400
    if time.time() > rec["expires"]:
        return jsonify({"success": False, "ok": False, "error": "Kodun süresi doldu"}), 400
    if rec["attempts"] >= 5:
        return jsonify({"success": False, "ok": False, "error": "Çok fazla deneme"}), 429
    if rec["code"] != code:
        rec["attempts"] += 1
        return jsonify({"success": False, "ok": False, "error": "Kod hatalı"}), 400

    del OTP_STORE[email]
    return jsonify({"success": True, "ok": True, "message": "Doğrulandı"})

# Hem /send-code hem /send-otp
@app.route("/send-code", methods=["POST"])
@app.route("/send-otp", methods=["POST"])
def send_code():
    return _send_logic()

# Hem /verify-code hem /verify-otp
@app.route("/verify-code", methods=["POST"])
@app.route("/verify-otp", methods=["POST"])
def verify_code():
    return _verify_logic()

@app.route("/")
def index():
    return send_from_directory(".", "sarsilmaz_ai.html")

@app.route("/health")
def health():
    return jsonify({"status": "ok"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
