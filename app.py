import os, random, time, smtplib
from email.mime.text import MIMEText
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import requests

app = Flask(__name__)
CORS(app)

OTP_STORE = {}  # email -> {code, expires, attempts}

BREVO_API_KEY = os.environ.get("BREVO_API_KEY")
SENDER_EMAIL = os.environ.get("SENDER_EMAIL")

def generate_otp():
    return str(random.randint(100000, 999999))

def send_email_brevo(to_email, code):
    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "content-type": "application/json",
        "api-key": BREVO_API_KEY,
    }
    payload = {
        "sender": {"name": "Sarsılmaz AI", "email": SENDER_EMAIL},
        "to": [{"email": to_email}],
        "subject": "Sarsılmaz AI Doğrulama Kodu",
        "htmlContent": f"<h2>Doğrulama kodunuz:</h2><h1>{code}</h1><p>10 dakika geçerlidir.</p>",
    }
    r = requests.post(url, json=payload, headers=headers, timeout=20)
    return r.status_code in (200, 201)

@app.route("/")
def index():
    return send_from_directory(".", "sarsilmaz_ai.html")

@app.route("/send-otp", methods=["POST"])
def send_otp():
    data = request.get_json()
    email = (data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"success": False, "error": "Geçersiz e-posta"}), 400

    code = generate_otp()
    OTP_STORE[email] = {
        "code": code,
        "expires": time.time() + 600,
        "attempts": 0,
    }
    ok = send_email_brevo(email, code)
    if not ok:
        return jsonify({"success": False, "error": "Mail gönderilemedi"}), 500
    return jsonify({"success": True})

@app.route("/verify-otp", methods=["POST"])
def verify_otp():
    data = request.get_json()
    email = (data.get("email") or "").strip().lower()
    code = (data.get("code") or "").strip()

    rec = OTP_STORE.get(email)
    if not rec:
        return jsonify({"success": False, "error": "Kod bulunamadı"}), 400
    if time.time() > rec["expires"]:
        return jsonify({"success": False, "error": "Kodun süresi doldu"}), 400
    if rec["attempts"] >= 5:
        return jsonify({"success": False, "error": "Çok fazla deneme"}), 429
    if rec["code"] != code:
        rec["attempts"] += 1
        return jsonify({"success": False, "error": "Kod hatalı"}), 400

    del OTP_STORE[email]
    return jsonify({"success": True})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
