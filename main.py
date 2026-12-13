
import os
import requests
import hashlib
from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route("/")
def accueil():
    return "Chasseur de Pepites : en ligne !"

def envoyer_telegram(message):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    try:
        response = requests.post(
            url,
            data={"chat_id": chat_id, "text": message},
            timeout=15
        )
        return response.ok
    except requests.RequestException:
        return False

@app.route("/test-ebay")
def test_ebay():
    client_id = os.environ.get("EBAY_CLIENT_ID")
    client_secret = os.environ.get("EBAY_CLIENT_SECRET")

    if not client_id or not client_secret:
        return "Clés eBay manquantes dans Render."

    url = "https://api.ebay.com/identity/v1/oauth2/token"

    try:
        response = requests.post(
            url,
            auth=(client_id, client_secret),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope"
            },
            timeout=20
        )

        if response.ok:
            return "Connexion eBay réussie ! Jeton d'accès obtenu."

        return f"Échec de connexion eBay. Code : {response.status_code}"

    except requests.RequestException:
        return "Impossible de joindre eBay pour le moment."

@app.route("/test-telegram")
def test_telegram():
    if envoyer_telegram("🚀 Chasseur de Pepites opérationnel !"):
        return "Message envoyé !"
    return "Erreur Telegram."

@app.route("/ebay-notification", methods=["POST"])
def ebay_notification():
    secret = os.environ.get("WEBHOOK_SECRET")

    if not secret or request.headers.get("X-Webhook-Secret") != secret:
        return jsonify({"error": "Accès refusé"}), 403

    data = request.get_json(silent=True) or request.form

    titre = data.get("title", "Nouvelle annonce")
    texte = data.get("text", "")
    source = data.get("source", "Annonce")

    message = (
        f"🔎 ALERTE {str(source).upper()}\n"
        f"{titre}\n"
        f"{texte}"
    )

    if envoyer_telegram(message):
        return jsonify({"sent": True}), 200

    return jsonify({"sent": False}), 502

if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )    
@app.route("/ebay-account-deletion", methods=["GET", "POST"])
def ebay_account_deletion():
    if request.method == "GET":
        challenge_code = request.args.get("challenge_code")
        verification_token = os.environ.get("EBAY_VERIFICATION_TOKEN")
        endpoint = "https://chasseur-de-pepites.onrender.com/ebay-account-deletion"

        if not challenge_code or not verification_token:
            return jsonify({"error": "Configuration manquante"}), 400

        challenge_response = hashlib.sha256(
            (challenge_code + verification_token + endpoint).encode("utf-8")
        ).hexdigest()

        return jsonify({"challengeResponse": challenge_response})

    return "", 200

    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
