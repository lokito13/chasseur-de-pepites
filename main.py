import os
import requests
import hashlib
from flask import Flask, request, jsonify

app = Flask(__name__)

# ----------------------------
# OUTILS GENERAUX
# ----------------------------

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

        return reponse.json().get("items", [])

    except (requests.RequestException, ValueError):
        return None


def envoyer_telegram(message):
    token = os.environ.get("TELEGRAM_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    try:
        response = requests.post(
            url,
            data={"chat_id": chat_id, "text": message[:4000]},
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
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope"
            },
            timeout=20
        )

        if response.ok:
            return response.json().get("access_token"), None

        return None, f"Erreur OAuth : {response.status_code}"

    except (requests.RequestException, ValueError):
        return None, "Impossible de joindre eBay."


# ----------------------------
# ROUTES DE BASE ET TESTS
# ----------------------------

@app.route("/")
def accueil():
    return "Chasseur de Pepites : en ligne !"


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
            params={"q": "Omega", "limit": 5},
            timeout=20
        )

        if not response.ok:
            return (
                f"Recherche eBay refusée. Code : {response.status_code}. "
                f"Réponse : {response.text[:500]}"
            )

        items = response.json().get("itemSummaries", [])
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

    except (requests.RequestException, ValueError):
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

    recherches = [
        "Omega montre vintage",
        "Longines montre vintage",
        "Tissot montre vintage",
        "Seiko montre ancienne",
        "Lip montre ancienne",
        "Zenith montre vintage",
        "Cartier montre ancienne",
        "Jaeger LeCoultre montre",
        "Universal Geneve montre",
        "Breitling montre ancienne",
        "montre gousset ancienne",
        "montre or 18 carats ancienne",
        "montre plaquée or vintage"
    ]

    exclusions = [
        "swatch", "omega 3", "huile", "bracelet seul", "boite seule",
        "livre", "publicite", "depliant", "dépliant", "brochure",
        "etui", "étui", "coffret", "rangement", "catalogue",
        "cadran seul", "mouvement seul", "facture", "aiguilles",
        "hands", "pièce détachée", "lot mouvements", "incomplets",
        "parts", "porte montre"
    ]

    annonces = []

    for recherche in recherches:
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
                continue

            for item in response.json().get("itemSummaries", []):
                titre = item.get("title", "")
                if any(mot in titre.lower() for mot in exclusions):
                    continue

                prix = item.get("price", {})
                options = item.get("shippingOptions") or [{}]
                livraison_info = options[0].get("shippingCost", {})
                montant = float(prix.get("value", 0))
                livraison = float(livraison_info.get("value", 0))

                annonces.append({
                    "marque_recherchee": recherche,
                    "titre": titre,
                    "prix": prix.get("value"),
                    "etat": item.get("condition"),
                    "livraison": livraison,
                    "cout_total": round(montant + livraison, 2),
                    "devise": prix.get("currency"),
                    "lien": item.get("itemWebUrl")
                })

        except (requests.RequestException, ValueError, TypeError, IndexError):
            continue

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

    try:
        reponse = requests.get(
            "https://api.compsapi.com/v1/usage",
            headers={"X-API-Key": cle},
            timeout=20
        )
        return reponse.text, reponse.status_code
    except requests.RequestException:
        return "Erreur de connexion à CompsAPI.", 502


@app.route("/test-ventes")
def test_ventes():
    ventes = rechercher_ventes_terminees("Seiko montre quartz vintage")
    if ventes is None:
        return jsonify({"erreur": "Recherche CompsAPI impossible."}), 502

    exclusions = [
        "bracelet", "strap", "sangle", "pièce détachée",
        "parts", "movement", "mouvement seul"
    ]

    ventes = [
        item for item in ventes
        if not any(
            mot in item.get("title", "").lower()
            for mot in exclusions
        )
    ]

    return jsonify({"count": len(ventes), "items": ventes})


@app.route("/test-calcul")
def test_calcul():
    return jsonify(calculer_rentabilite(25, 100, 12, 3))


@app.route("/test-analyse")
def test_analyse():
    ventes = rechercher_ventes_terminees("Seiko 5Y91 5030")
    recherche_large = False

    if ventes is None:
        return jsonify({"erreur": "CompsAPI indisponible."}), 502

    if not ventes:
        ventes = rechercher_ventes_terminees("Seiko montre quartz vintage")
        recherche_large = True

    return jsonify({
        "nombre_ventes": len(ventes) if ventes else 0,
        "recherche_large": recherche_large,
        "ventes": ventes or []
    })


# ----------------------------
# MOTEUR DE RECHERCHE ET COMPARAISON
# ----------------------------

MOTS_INUTILES = {
    "montre", "vintage", "ancien", "ancienne", "homme", "femme",
    "objet", "rare", "lot", "collection", "occasion", "pour",
    "avec", "the", "and", "jouet", "original", "retro", "rétro",
    "figurine", "personnage", "de", "la", "le", "les", "des", "du",
    "et", "en", "un", "une", "sur", "avec", "sans"
}

EXCLUSIONS_ANNONCES = [
    "bracelet seul", "bracelet cuir", "bracelet montre", "bracelet de montre",
    "boucle ardillon", "boucle seule", "boite seule", "boîte seule",
    "pièce détachée", "parts only", "mouvement seul", "cadran seul",
    "livre seul", "notice seule", "publicité seule", "boitier seul",
    "boîtier seul", "verre seul", "aiguilles seules", "lot de pièces"
]

MOTS_CLES_CATEGORIES = {
    "Montres": ["montre", "montres", "watch", "gousset", "chronographe"],
    "Argenterie": ["argenterie", "christofle", "ménagère", "menagere", "couverts", "metal argenté", "métal argenté", "silver"],
    "Antiquités": ["ancien", "ancienne", "antique", "bronze", "cristal", "baccarat", "daum", "céramique", "ceramique", "porcelaine", "objet"],
    "Jouets": ["jouet", "lego", "figurine", "playmobil", "mattel", "dinky", "majorette", "tintin", "poupée", "poupee"],
    "Tableaux": ["tableau", "peinture", "lithographie", "sérigraphie", "serigraphie", "gravure", "toile", "aquarelle"],
    "Collections": ["pièce", "piece", "monnaie", "médaille", "medaille", "collection", "timbre", "carte", "insigne", "jeton"]
}

EXCLUSIONS_PAR_CATEGORIE = {
    "Montres": ["bracelet", "strap", "boucle", "cadran seul", "mouvement seul", "boitier seul", "boîtier seul", "pièce détachée", "pieces detachees"],
    "Argenterie": ["cuillère doseuse seule", "cuillere doseuse seule", "pochette", "emballage", "reproduction"],
    "Jouets": ["boite vide", "boîte vide", "notice seule", "emballage vide", "pièce détachée", "pieces detachees"],
    "Tableaux": ["cadre seul", "reproduction poster", "affiche moderne", "impression numérique"],
    "Collections": ["album vide", "classeur vide", "reproduction", "copie"]
}


def annonce_adaptee_categorie(titre, categorie):
    titre = titre.lower()
    if any(mot in titre for mot in EXCLUSIONS_ANNONCES):
        return False
    if any(mot in titre for mot in EXCLUSIONS_PAR_CATEGORIE.get(categorie, [])):
        return False
    mots = MOTS_CLES_CATEGORIES.get(categorie, [])
    return any(mot in titre for mot in mots)


def mots_utiles(titre):
    resultat = []

    for mot in titre.lower().replace("-", " ").split():
        mot = "".join(c for c in mot if c.isalnum())

        if (
            len(mot) >= 2
            and mot not in MOTS_INUTILES
            and mot not in resultat
        ):
            resultat.append(mot)

    return resultat


def comparer_titres(titre_annonce, titre_vente):
    annonce = set(mots_utiles(titre_annonce))
    vente = set(mots_utiles(titre_vente))

    communs = annonce.intersection(vente)

    return len(communs) >= 2 and len(communs) / max(len(vente), 1) >= 0.35


def extraire_prix_vente(vente):
    # On privilégie les champs de prix natif en euros.
    if vente.get("native_price_estimated", False):
        return None

    devise = vente.get("native_currency") or vente.get("currency")
    prix = vente.get("native_price")

    if prix is None:
        prix = vente.get("price")

    if devise != "EUR" or prix is None:
        return None

    try:
        prix = float(prix)
    except (TypeError, ValueError):
        return None

    return prix if prix > 0 else None


def analyser_annonce(annonce):
    mots = mots_utiles(annonce["titre"])
    # Recherche CompsAPI ciblée : on évite les termes génériques et les accessoires.
    mots_categorie = {
        "Montres": "montre",
        "Argenterie": "argenterie",
        "Antiquités": "objet ancien",
        "Jouets": "jouet ancien",
        "Tableaux": "tableau",
        "Collections": "objet collection"
    }
    termes = [mot for mot in mots if mot not in {"bracelet", "cuir", "boucle", "ardillon"}]
    recherche = " ".join(([mots_categorie.get(annonce["categorie"], "objet")] + termes[:3])).strip()

    if not recherche:
        recherche = mots_categorie.get(annonce["categorie"], annonce["titre"][:60])

    ventes = rechercher_ventes_terminees(recherche) or []
    comparables = []

    for vente in ventes:
        titre_vente = vente.get("title", "")

        if not comparer_titres(annonce["titre"], titre_vente):
            continue

        prix = extraire_prix_vente(vente)

        if prix is not None:
            comparables.append(prix)

    comparables.sort()
    nombre = len(comparables)
    prix_median = None

    if nombre:
        milieu = nombre // 2
        if nombre % 2:
            prix_median = comparables[milieu]
        else:
            prix_median = (comparables[milieu - 1] + comparables[milieu]) / 2

    cout = annonce["cout_total"]
    multiple = prix_median / cout if prix_median and cout > 0 else 0

    try:
        taux = float(os.environ.get("FRAIS_VENTE_TAUX", "0"))
        autres_frais = float(os.environ.get("AUTRES_FRAIS", "0"))
    except ValueError:
        taux = 0
        autres_frais = 0

    frais_vente = prix_median * taux / 100 if prix_median else 0
    benefice = (
        prix_median - cout - frais_vente - autres_frais
        if prix_median is not None else None
    )

    confirme = nombre >= 3 and multiple >= 4

    return {
        "titre": annonce["titre"],
        "categorie": annonce["categorie"],
        "prix_achat": annonce["prix"],
        "livraison": annonce["livraison"],
        "cout_total": cout,
        "recherche_comps": recherche,
        "nombre_comparables": nombre,
        "prix_revente_median": round(prix_median, 2) if prix_median is not None else None,
        "multiple": round(multiple, 2),
        "benefice_net_estime": round(benefice, 2) if benefice is not None else None,
        "classement": "À saisir" if confirme else "Opportunité à étudier",
        "lien": annonce["lien"]
    }


@app.route("/lancer-chasse")
def lancer_chasse():
    token, erreur = obtenir_jeton_ebay()

    if not token:
        return jsonify({"erreur": erreur}), 500

    recherches = [
        ("Montres", "Omega Longines Tissot Seiko montre vintage"),
        ("Argenterie", "Christofle ménagère métal argenté argenterie"),
        ("Antiquités", "objet ancien bronze cristal baccarat"),
        ("Jouets", "Lego vintage jouet ancien figurine"),
        ("Tableaux", "tableau ancien peinture signé lithographie"),
        ("Collections", "pièce monnaie objet collection vintage")
    ]

    annonces = []
    deja_vues = set()

    for categorie, recherche in recherches:
        try:
            response = requests.get(
                "https://api.ebay.com/buy/browse/v1/item_summary/search",
                headers={
                    "Authorization": f"Bearer {token}",
                    "X-EBAY-C-MARKETPLACE-ID": "EBAY_FR"
                },
                params={"q": recherche, "limit": 10},
                timeout=20
            )

            if not response.ok:
                continue

            for item in response.json().get("itemSummaries", []):
                titre = item.get("title", "")
                lien = item.get("itemWebUrl", "")
                identifiant = item.get("itemId") or lien

                if not identifiant or identifiant in deja_vues:
                    continue

                if not annonce_adaptee_categorie(titre, categorie):
                    continue

                prix = item.get("price", {})
                options = item.get("shippingOptions") or [{}]
                livraison_info = options[0].get("shippingCost", {})

                try:
                    montant = float(prix.get("value", 0))
                    livraison = float(livraison_info.get("value", 0))
                except (TypeError, ValueError):
                    continue

                if montant <= 0 or prix.get("currency") != "EUR":
                    continue

                deja_vues.add(identifiant)

                annonces.append({
                    "categorie": categorie,
                    "titre": titre,
                    "prix": montant,
                    "livraison": livraison,
                    "cout_total": round(montant + livraison, 2),
                    "lien": lien
                })

        except (requests.RequestException, ValueError, TypeError, IndexError):
            continue

    # Conserver une seule annonce par catégorie pour éviter les doublons.
    meilleures = {}

    for annonce in annonces:
        categorie = annonce["categorie"]

        if (
            categorie not in meilleures
            or annonce["cout_total"] < meilleures[categorie]["cout_total"]
        ):
            meilleures[categorie] = annonce

    # Maximum trois appels CompsAPI par lancement, dans trois catégories distinctes.
    selection = sorted(
        meilleures.values(),
        key=lambda annonce: annonce["cout_total"]
    )[:3]

    analyses = [analyser_annonce(annonce) for annonce in selection]

    a_saisir = [
        analyse for analyse in analyses
        if analyse["classement"] == "À saisir"
    ]

    a_etudier = [
        analyse for analyse in analyses
        if analyse["classement"] == "Opportunité à étudier"
    ]

    if analyses:
        lignes = ["🔎 CHASSEUR DE PÉPITES"]

        for analyse in analyses:
            lignes.append(
                f"\n{analyse['classement']} - {analyse['categorie']}\n"
                f"{analyse['titre'][:90]}\n"
                f"Achat total : {analyse['cout_total']} €\n"
                f"Comparables : {analyse['nombre_comparables']}\n"
                f"Multiple : x{analyse['multiple']}\n"
                f"{analyse['lien']}"
            )

        envoyer_telegram("\n".join(lignes))

    return jsonify({
        "annonces_trouvees": len(annonces),
        "categories_representees": len(meilleures),
        "annonces_analysees": len(analyses),
        "requetes_compsapi_max": 3,
        "a_saisir": a_saisir,
        "opportunites_a_etudier": a_etudier
    })


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", 10000))
    )
