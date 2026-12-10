import os
import requests
from flask import Flask, request, jsonify

app = Flask(__name__)

@app.route("/")
def accueil():
    return "Chasseur de Pepites : en ligne !"

@app.route("/test-telegram")
def test_telegram():
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        return "Configuration Telegram manquante."

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    response = requests.post(url, data={
        "chat_id": chat_id,
        "text": "🚀 Chasseur de Pepites opérationnel !"
    })

    return "Message envoyé !" if response.ok else "Erreur Telegram."

@app.route("/ebay-notification", methods=["POST"])
def ebay_notification():
    secret = os.environ.get("WEBHOOK_SECRET")

    if not secret or request.headers.get("X-Webhook-Secret") != secret:
        return jsonify({"error": "Accès refusé"}), 403

    data = request.get_json(silent=True) or request.form

    titre = data.get("title", "Nouvelle annonce eBay")
    texte = data.get("text", "")

    message = f"🔎 ALERTE EBAY\n{titre}\n{texte}"

    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        return jsonify({"error": "Telegram non configuré"}), 500

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    response = requests.post(url, data={
        "chat_id": chat_id,
        "text": message
    })

    return jsonify({"sent": response.ok}), 200 if response.ok else 502

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
