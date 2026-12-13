
import os
import requests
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
