
import os
import requests
from flask import Flask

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

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))
