
import os
import requests
import hashlib
from flask import Flask, request, jsonify

app = Flask(__name__)
def calculer_rentabilite(cout_achat, prix_revente, frais_vente=0, autres_frais=0):
    multiple = prix_revente / cout_achat if cout_achat > 0 else 0
    benefice = prix_revente - cout_achat - frais_vente - autres_frais

    return {
        "multiple": round(multiple, 2),
        "objectif_x4": multiple >= 4,
        "benefice_net": round(benefice, 2)
    }


def rechercher_ventes_terminees(recherche):
    cle = os.environ.get("COMPSAPI_KEY")

    if not cle:
        return None

    try:
        reponse = requests.get(
            "https://api.compsapi.com/v1/sold",
            headers={"X-API-Key": cle},
            params={
                "q": recherche,
                "days": 1095,
                "site": "FR",
                "native_price": 1,
                "best_offer": 1,
                "size": 10
            },
            timeout=30
        )

        if reponse.status_code != 200:
            return None

        data = reponse.json()
        return data.get("items", [])

    except requests.RequestException:
        return None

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

def obtenir_jeton_ebay():
    client_id = os.environ.get("EBAY_CLIENT_ID")
    client_secret = os.environ.get("EBAY_CLIENT_SECRET")

    if not client_id or not client_secret:
        return None, "Clés eBay manquantes."

    try:
        response = requests.post(
            "https://api.ebay.com/identity/v1/oauth2/token",
            auth=(client_id, client_secret),
            headers={
                "Content-Type": "application/x-www-form-urlencoded"
            },
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope"
            },
            timeout=20
        )

        if response.ok:
            return response.json().get("access_token"), None

        return None, f"Erreur OAuth : {response.status_code}"

    except requests.RequestException:
        return None, "Impossible de joindre eBay."

@app.route("/test-ebay")
def test_ebay():
    token, erreur = obtenir_jeton_ebay()

    if token:
        return "Connexion eBay réussie ! Jeton d'accès obtenu."

    return erreur

@app.route("/test-ebay-search")
def test_ebay_search():
    token, erreur = obtenir_jeton_ebay()

    if not token:
        return erreur

    try:
        response = requests.get(
            "https://api.ebay.com/buy/browse/v1/item_summary/search",
            headers={
                "Authorization": f"Bearer {token}",
                "X-EBAY-C-MARKETPLACE-ID": "EBAY_FR"
            },
            params={
                "q": "Omega",
                "limit": 5
            },
            timeout=20
        )

        if not response.ok:
            return (
                f"Recherche eBay refusée. "
                f"Code : {response.status_code}. "
                f"Réponse : {response.text[:500]}"
            )

        data = response.json()
        items = data.get("itemSummaries", [])

        if not items:
            return "Recherche réussie, mais aucune annonce trouvée."

        resultats = []

        for item in items:
            prix = item.get("price", {})
            resultats.append({
                "titre": item.get("title"),
                "prix": prix.get("value"),
                "devise": prix.get("currency"),
                "lien": item.get("itemWebUrl")
            })

        return jsonify({
            "recherche": "Omega",
            "nombre_resultats": len(resultats),
            "annonces": resultats
        })

    except requests.RequestException:
        return "Erreur pendant la recherche eBay."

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

@app.route("/ebay-account-deletion", methods=["GET", "POST"])
def ebay_account_deletion():
    if request.method == "GET":
        challenge_code = request.args.get("challenge_code")
        verification_token = os.environ.get("EBAY_VERIFICATION_TOKEN")
        endpoint = (
            "https://chasseur-de-pepites.onrender.com"
            "/ebay-account-deletion"
        )

        if not challenge_code or not verification_token:
            return jsonify({"error": "Configuration manquante"}), 400

        challenge_response = hashlib.sha256(
            (challenge_code + verification_token + endpoint).encode("utf-8")
        ).hexdigest()

        return jsonify({"challengeResponse": challenge_response})

    return "", 200

    
@app.route("/test-montres")
def test_montres():
    token, erreur = obtenir_jeton_ebay()

    if not token:
        return erreur

    marques = [
    "Omega montre vintage", "Longines montre vintage", "Tissot montre vintage",
    "Seiko montre ancienne", "Lip montre ancienne", "Zenith montre vintage",
    "Cartier montre ancienne", "Jaeger LeCoultre montre", "Universal Geneve montre",
    "Breitling montre ancienne", "montre gousset ancienne",
    "montre or 18 carats ancienne", "montre plaquée or vintage"
]
    exclusions = [
    "swatch", "omega 3", "huile",
    "bracelet seul", "boite seule",
    "livre", "publicite", "depliant", "dépliant", "brochure",
    "etui", "étui", "coffret",
    "rangement", "catalogue",
    "cadran seul", "mouvement seul" ,  "facture", "aiguilles", "hands",
    "pièce détachée", "lot mouvements", "incomplets", "parts", "porte montre"
]

    annonces = []

    for recherche in marques:
        try:
            response = requests.get(
                "https://api.ebay.com/buy/browse/v1/item_summary/search",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-EBAY-C-MARKETPLACE-ID": "EBAY_FR"
                },
                params={"q": recherche, "limit": 20},
                timeout=20
            )

            if not response.ok:
                return (
                    f"Erreur eBay pour {recherche} : "
                    f"{response.status_code} - {response.text[:300]}"
                )

            items = response.json().get("itemSummaries", [])

            for item in items:
                titre = item.get("title", "")
                titre_min = titre.lower()

                if any(mot in titre_min for mot in exclusions):
                    continue

                prix = item.get("price", {})

                annonces.append({
                    "marque_recherchee": recherche,
                    "titre": titre,
                    "prix": prix.get("value"),
                    "etat": item.get("condition"),
"livraison": item.get("shippingOptions", [{}])[0].get("shippingCost", {}).get("value", "0"),
                    "cout_total": round(float(prix.get("value", 0)) + float(item.get("shippingOptions", [{}])[0].get("shippingCost", {}).get("value", "0")), 2),
                    "devise": prix.get("currency"),
                    "lien": item.get("itemWebUrl")
                })

        except requests.RequestException:
            return "Erreur de connexion à eBay."
    annonces.sort(key=lambda x: x["cout_total"])
    return jsonify({
        
        "nombre_annonces": min(len(annonces), 10),
        "annonces": annonces[:10]
    })


@app.route("/test-compsapi")
def test_compsapi():
    cle = os.environ.get("COMPSAPI_KEY")

    if not cle:
        return "Clé CompsAPI introuvable dans Render."

    reponse = requests.get(
        "https://api.compsapi.com/v1/usage",
        headers={"X-API-Key": cle},
        timeout=20
    )

    return reponse.text, reponse.status_code


@app.route("/test-ventes")
def test_ventes():
    cle = os.environ.get("COMPSAPI_KEY")

    if not cle:
        return "Clé CompsAPI introuvable."

    reponse = requests.get(
        "https://api.compsapi.com/v1/sold",
        headers={"X-API-Key": cle},
        params={
            "q": "Seiko montre quartz vintage",
            "days": 1095,
            "site": "FR",
            "native_price": 1,
            "best_offer": 1,
            "size": 10
        },
        timeout=30
    )

    if reponse.status_code != 200:
        return reponse.text, reponse.status_code

    data = reponse.json()

    exclusions_ventes = [
        "bracelet", "strap", "sangle",
        "pièce détachée", "parts", "movement",
        "mouvement seul"
    ]

    data["items"] = [
        item for item in data.get("items", [])
        if not any(
            mot in item.get("title", "").lower()
            for mot in exclusions_ventes
        )
    ]

    data["count"] = len(data["items"])

    return jsonify(data), reponse.status_code

@app.route("/test-calcul")
def test_calcul():
    resultat = calculer_rentabilite(25, 100, 12, 3)
    return jsonify(resultat)

@app.route("/test-analyse")
def test_analyse():
    ventes = rechercher_ventes_terminees("Seiko 5Y91 5030")

    recherche_large = False

    if not ventes:
        ventes = rechercher_ventes_terminees("Seiko montre quartz vintage")
        recherche_large = True

    return jsonify({
        "nombre_ventes": len(ventes) if ventes else 0,
        "recherche_large": recherche_large,
        "ventes": ventes or []
    })


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
