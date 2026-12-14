import os
import hashlib
import requests
from flask import Flask, request, jsonify
from moteur import analyser, score, accessoire, normaliser

app = Flask(__name__)
URL = 'https://api.ebay.com/buy/browse/v1/item_summary/search'

def calculer_rentabilite(cout_achat, prix_revente, frais_vente=0, autres_frais=0):
    m = prix_revente / cout_achat if cout_achat > 0 else 0
    return dict(multiple=round(m,2), objectif_x4=m>=4, benefice_net=round(prix_revente-cout_achat-frais_vente-autres_frais,2))

def rechercher_ventes_terminees(recherche):
    cle = os.getenv('COMPSAPI_KEY')
    if not cle: return None
    try:
        r = requests.get('https://api.compsapi.com/v1/sold', headers={'X-API-Key':cle}, params=dict(q=recherche,days=1095,site='FR',native_price=1,best_offer=1,size=10), timeout=30)
        return r.json().get('items',[]) if r.ok else None
    except (requests.RequestException, ValueError): return None

def envoyer_telegram(message):
    token, chat = os.getenv('TELEGRAM_TOKEN'), os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat: return False
    try:
        return requests.post(f'https://api.telegram.org/bot{token}/sendMessage',data={'chat_id':chat,'text':message[:4000]},timeout=15).ok
    except requests.RequestException: return False

def obtenir_jeton_ebay():
    cid, secret = os.getenv('EBAY_CLIENT_ID'), os.getenv('EBAY_CLIENT_SECRET')
    if not cid or not secret: return None,'Clés eBay manquantes.'
    try:
        r=requests.post('https://api.ebay.com/identity/v1/oauth2/token',auth=(cid,secret),headers={'Content-Type':'application/x-www-form-urlencoded'},data={'grant_type':'client_credentials','scope':'https://api.ebay.com/oauth/api_scope'},timeout=20)
        return (r.json().get('access_token'),None) if r.ok else (None,f'Erreur OAuth : {r.status_code}')
    except (requests.RequestException,ValueError): return None,'Impossible de joindre eBay.'

def recherche_ebay(token,q,limit=10):
    try:
        r=requests.get(URL,headers={'Authorization':f'Bearer {token}','X-EBAY-C-MARKETPLACE-ID':'EBAY_FR'},params={'q':q,'limit':limit,'filter':'buyingOptions:{FIXED_PRICE}'},timeout=8)
        return r.json().get('itemSummaries',[]) if r.ok else None
    except (requests.RequestException,ValueError): return None

@app.route('/')
def accueil(): return 'Chasseur de Pepites : en ligne !'

@app.route('/test-ebay')
def test_ebay():
    t,e=obtenir_jeton_ebay()
    return "Connexion eBay réussie ! Jeton d'accès obtenu." if t else e

@app.route('/test-ebay-search')
def test_ebay_search():
    t,e=obtenir_jeton_ebay()
    if not t: return jsonify(erreur=e),502
    items=recherche_ebay(t,'Omega',5)
    if items is None: return jsonify(erreur='Recherche eBay impossible'),502
    a=[dict(titre=i.get('title'),prix=i.get('price',{}).get('value'),devise=i.get('price',{}).get('currency'),lien=i.get('itemWebUrl')) for i in items]
    return jsonify(recherche='Omega',nombre_resultats=len(a),annonces=a)

@app.route('/test-telegram')
def test_telegram(): return 'Message envoyé !' if envoyer_telegram('🚀 Chasseur de Pepites opérationnel !') else 'Erreur Telegram.'

@app.route('/ebay-notification',methods=['POST'])
def ebay_notification():
    s=os.getenv('WEBHOOK_SECRET')
    if not s or request.headers.get('X-Webhook-Secret')!=s: return jsonify(error='Accès refusé'),403
    d=request.get_json(silent=True) or request.form
    ok=envoyer_telegram(f"🔎 ALERTE {str(d.get('source','Annonce')).upper()}\n{d.get('title','Nouvelle annonce')}\n{d.get('text','')}")
    return jsonify(sent=ok),200 if ok else 502

@app.route('/ebay-account-deletion',methods=['GET','POST'])
def ebay_account_deletion():
    if request.method=='POST': return '',200
    c=request.args.get('challenge_code'); v=os.getenv('EBAY_VERIFICATION_TOKEN')
    if not c or not v: return jsonify(error='Configuration manquante'),400
    return jsonify(challengeResponse=hashlib.sha256((c+v+'https://chasseur-de-pepites.onrender.com/ebay-account-deletion').encode()).hexdigest())

@app.route('/test-compsapi')
def test_compsapi():
    cle=os.getenv('COMPSAPI_KEY')
    if not cle: return 'Clé CompsAPI introuvable.',400
    try:
        r=requests.get('https://api.compsapi.com/v1/usage',headers={'X-API-Key':cle},timeout=20)
        return r.text,r.status_code
    except requests.RequestException: return 'Erreur CompsAPI.',502

@app.route('/test-ventes')
def test_ventes():
    v=rechercher_ventes_terminees('Seiko montre quartz vintage')
    if v is None: return jsonify(erreur='CompsAPI indisponible'),502
    v=[i for i in v if not accessoire(i.get('title',''))]
    return jsonify(count=len(v),items=v)

@app.route('/test-calcul')
def test_calcul(): return jsonify(calculer_rentabilite(25,100,12,3))

@app.route('/test-analyse')
def test_analyse():
    v=rechercher_ventes_terminees('Seiko 5Y91 5030')
    if v is None: return jsonify(erreur='CompsAPI indisponible'),502
    return jsonify(nombre_ventes=len(v),recherche_large=False,ventes=v)

RECHERCHES=[('Montres','Omega Longines Tissot Seiko montre vintage'),('Argenterie','Christofle ménagère métal argenté argenterie'),('Antiquités','objet ancien bronze cristal baccarat'),('Jouets','Lego vintage jouet ancien figurine'),('Tableaux','tableau ancien peinture signé lithographie'),('Collections','pièce monnaie objet collection vintage')]
CLES={'Montres':'montre watch gousset chronographe omega seiko tissot longines','Argenterie':'argenterie christofle menagere couverts argent silver','Antiquités':'bronze cristal baccarat daum ceramique porcelaine','Jouets':'jouet lego figurine playmobil mattel dinky majorette tintin poupee','Tableaux':'tableau peinture lithographie serigraphie gravure toile aquarelle','Collections':'piece monnaie medaille collection timbre carte insigne jeton'}

def convertir(i,cat):
    titre=i.get('title',''); lien=i.get('itemWebUrl'); mots=set(normaliser(titre).split())
    if not lien or accessoire(titre) or not mots.intersection(CLES[cat].split()): return None
    if i.get('buyingOptions') and 'FIXED_PRICE' not in i['buyingOptions']: return None
    p=i.get('price',{}); s=(i.get('shippingOptions') or [{}])[0].get('shippingCost',{})
    if p.get('currency')!='EUR' or s.get('currency')!='EUR': return None
    try: prix=float(p['value']); livraison=float(s['value'])
    except (KeyError,ValueError,TypeError): return None
    if prix<=0 or livraison<0: return None
    return dict(titre=titre,categorie=cat,prix=prix,livraison=livraison,cout_total=round(prix+livraison,2),lien=lien,etat=i.get('condition'))

@app.route('/test-montres')
def test_montres():
    t,e=obtenir_jeton_ebay()
    if not t: return jsonify(erreur=e),502
    a=[]
    for q in ['Omega montre vintage','Longines montre vintage','Tissot montre vintage','Seiko montre ancienne']:
        for i in recherche_ebay(t,q,20) or []:
            x=convertir(i,'Montres')
            if x: a.append(x)
    a=sorted(a,key=lambda x:x['cout_total'])[:10]
    return jsonify(nombre_annonces=len(a),annonces=a)

@app.route('/lancer-chasse')
def lancer_chasse():
    t,e=obtenir_jeton_ebay()
    if not t: return jsonify(erreur=e),502
    annonces=[]; vus=set(); erreurs=[]
    for cat,q in RECHERCHES:
        items=recherche_ebay(t,q)
        if items is None: erreurs.append(cat); continue
        for i in items:
            ident=i.get('itemId') or i.get('itemWebUrl')
            if not ident or ident in vus: continue
            a=convertir(i,cat)
            if a: annonces.append(a); vus.add(ident)
    meilleures={}
    for a in annonces:
        cat=a['categorie']
        if cat not in meilleures or score(a)>score(meilleures[cat]): meilleures[cat]=a
    selection=sorted(meilleures.values(),key=score,reverse=True)[:3]
    analyses=[analyser(a,rechercher_ventes_terminees) for a in selection]
    bons=[a for a in analyses if a['classement']=='À saisir']
    autres=[a for a in analyses if a['classement']!='À saisir']
    lignes=['🔎 CHASSEUR DE PÉPITES — vérification manuelle nécessaire']
    for a in analyses:
        m=a['multiple']; ratio=f'x{m}' if m is not None else 'inconnu'
        lignes.append(f"\n{a['classement']} - {a['categorie']}\n{a['titre'][:90]}\nAchat : {a['cout_total']} €\nComparables : {a['nombre_comparables']}\nMultiple : {ratio}\n{a['lien']}")
    ok=envoyer_telegram('\n'.join(lignes)) if analyses else False
    return jsonify(version='moteur-v2',annonces_trouvees=len(annonces),categories_representees=len(meilleures),annonces_analysees=len(analyses),requetes_compsapi_max=3,a_saisir=bons,opportunites_a_etudier=autres,erreurs_ebay=erreurs,telegram_envoye=ok)

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT','10000')))
