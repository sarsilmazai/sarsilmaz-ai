import os, time, random, requests
from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

OTP_STORE = {}
USERS = {}   # email -> {username, password, email}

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
        "htmlContent": f"<h2>Sarsılmaz AI</h2><p>Doğrulama kodunuz:</p><h1>{code}</h1><p>10 dakika geçerlidir.</p>",
    }
    try:
        r = requests.post(url, json=payload, headers=headers, timeout=20)
        return r.status_code in (200, 201)
    except Exception:
        return False

@app.route("/send-code", methods=["POST"])
@app.route("/send-otp", methods=["POST"])
def send_code():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or data.get("mail") or "").strip().lower()
    if not email or "@" not in email:
        return jsonify({"success": False, "error": "Geçersiz e-posta"}), 400
    code = generate_otp()
    OTP_STORE[email] = {"code": code, "expires": time.time() + 600, "attempts": 0}
    ok = send_email_brevo(email, code)
    if not ok:
        return jsonify({"success": False, "error": "Mail gönderilemedi"}), 500
    return jsonify({"success": True})

@app.route("/verify-code", methods=["POST"])
@app.route("/verify-otp", methods=["POST"])
def verify_code():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or data.get("mail") or "").strip().lower()
    code = (data.get("code") or data.get("otp") or "").strip()
    username = data.get("username") or data.get("name") or ""
    password = data.get("password") or ""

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

    USERS[email] = {"username": username, "password": password, "email": email}
    del OTP_STORE[email]
    return jsonify({"success": True})

@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    user = USERS.get(email)
    if not user or user["password"] != password:
        return jsonify({"success": False, "error": "E-posta veya şifre hatalı"}), 401
    return jsonify({"success": True, "user": {"email": email, "username": user["username"]}})

@app.route("/")
def index():
    return send_from_directory(".", "sarsilmaz_ai.html")

@app.route("/health")
def health():
    return jsonify({"status": "ok"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
