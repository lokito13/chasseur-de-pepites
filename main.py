import os
import hashlib
import requests
from flask import Flask, request, jsonify
import re
import unicodedata
import statistics
import math
import os


def normaliser(t):
    return ' '.join(re.findall(r'[a-z0-9]+', unicodedata.normalize('NFKD', str(t).lower()).encode('ascii','ignore').decode()))

STOP = set('montre watch vintage ancien ancienne homme femme objet rare lot collection occasion pour avec sans the and jouet original retro figurine personnage de la le les des du et en un une sur bon etat neuf neuve doccas tableau'.split())
MARQUES = set('omega longines tissot seiko lip zenith cartier breitling rado timex rolex'.split())

def mots(t):
    return list(dict.fromkeys(x for x in normaliser(t).split() if len(x)>1 and x not in STOP))

def reference(t):
    for m in re.finditer(r'(?=\b([A-Z0-9]{3,5})[- ]([A-Z0-9]{4,5})\b)', str(t).upper()):
        if all(any(c.isdigit() for c in g) for g in m.groups()):
            return '-'.join(m.groups())
    m = re.search(r'\b(?:ref(?:erence)?\.?\s*)([0-9][0-9.]{3,}[A-Z0-9]*)', str(t), re.I)
    return m.group(1).upper() if m else None

def marque(t):
    return set(normaliser(t).split()) & MARQUES

def accessoire(t):
    n = normaliser(t)
    return bool(re.search(r'\b(bracelet seul|bracelet pour|bracelet de montre|bracelet montre|bracelet cuir|watch band|strap|boucle seule|cadran seul|mouvement seul|boitier seul|parts|piece detachee|facture|catalogue|boite vide)\b', n))

def risque(t):
    return bool(re.search(r'\b(hs|pour pieces|non test[eé]|a reparer|ne fonctionne pas|incomplet|replica|reproduction|defectueux|broken|not working)\b', normaliser(t)))

def score(a):
    t=a['titre']; c=a['cout_total']
    return 12*bool(reference(t))+5*bool(marque(t))+min(len(mots(t)),5)+4*(c<=30)-4*(a['livraison']>c*.45)-5*risque(t)

def analyser(a, rechercher):
    t=a['titre']; cat=a['categorie']; ref=reference(t); brands=marque(t)
    termes=mots(t)
    q=' '.join(sorted(brands)+[ref]) if ref and brands else ' '.join(termes[:5])
    q=q or t[:80]
    ventes=rechercher(q)
    vus=set(); fiables=[]; estimes=[]
    for v in ventes or []:
        ident=v.get('item_id')
        if not ident or ident in vus: continue
        vus.add(ident)
        tv=v.get('title','')
        if accessoire(tv) or risque(tv)!=risque(t): continue
        if cat=='Montres' and brands and marque(tv)!=brands: continue
        if ref:
            if reference(tv)!=ref: continue
        else:
            commun=set(termes)&set(mots(tv))
            if len(commun)<3 or len(commun)/max(len(termes),1)<.65: continue
        if v.get('native_currency')!='EUR': continue
        try: p=float(v.get('native_price'))
        except (ValueError,TypeError): continue
        if not math.isfinite(p) or p<=0: continue
        (estimes if v.get('native_price_estimated') is not False else fiables).append(p)
    prix=statistics.median(fiables or estimes) if fiables or estimes else None
    cout=a['cout_total']; multiple=prix/cout if prix is not None and cout>0 else None
    # Une correspondance textuelle seule ne confirme ni authenticite ni etat.
    confirme=bool(cat=='Montres' and ref and brands and len(fiables)>=3 and multiple is not None and multiple>=4 and not risque(t) and not accessoire(t))
    try:
        taux=float(os.environ['FRAIS_VENTE_TAUX']); frais=float(os.environ.get('AUTRES_FRAIS','0'))
        net=round(prix-cout-prix*taux/100-frais,2) if prix is not None else None
    except (KeyError,ValueError): net=None
    return dict(titre=t,categorie=cat,prix_achat=a['prix'],livraison=a['livraison'],cout_total=cout,recherche_comps=q,nombre_comparables=len(fiables)+len(estimes),comparables_prix_non_estimes=len(fiables),comparables_prix_estimes=len(estimes),erreur_compsapi=ventes is None,prix_revente_median=round(prix,2) if prix is not None else None,multiple=round(multiple,2) if multiple is not None else None,benefice_net_estime=net,classement='À saisir' if confirme else 'Opportunité à étudier',verification_manuelle_requise=True,lien=a['lien'])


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
        r=requests.get(URL,headers={'Authorization':f'Bearer {token}','X-EBAY-C-MARKETPLACE-ID':'EBAY_FR'},params={'q':q,'limit':limit,'filter':'buyingOptions:{FIXED_PRICE}','sort':'newlyListed'},timeout=8)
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

RECHERCHES=[('Montres','(Omega,Longines,Tissot,Seiko,Lip,Zenith,Cartier) montre'),('Montres','montre gousset ancienne'),('Argenterie','(Christofle,argenterie,menagere)'),('Antiquités','(bronze,Baccarat,Daum,cristal)'),('Jouets','(Lego,Dinky,Playmobil,Majorette)'),('Tableaux','(lithographie,peinture,aquarelle) signé'),('Collections','(monnaie,medaille,insigne) ancien')]

CLES={'Montres':'montre watch gousset chronographe omega seiko tissot longines','Argenterie':'argenterie christofle menagere couverts argent silver','Antiquités':'bronze cristal baccarat daum ceramique porcelaine','Jouets':'jouet lego figurine playmobil mattel dinky majorette tintin poupee','Tableaux':'tableau peinture lithographie serigraphie gravure toile aquarelle','Collections':'piece monnaie medaille collection timbre carte insigne jeton'}

CACHE_ANALYSES = {}

def convertir(i,cat):
    titre=i.get('title',''); lien=i.get('itemWebUrl'); mots=set(normaliser(titre).split())
    if cat=='Montres' and re.search(r'^(?:bracelet|boucle|cadran|mouvement|boitier|verre|watch strap|watch band)\b',normaliser(titre)): return None
    if not lien or accessoire(titre) or not mots.intersection(CLES[cat].split()): return None
    if i.get('buyingOptions') and 'FIXED_PRICE' not in i['buyingOptions']: return None
    p=i.get('price',{}); s=(i.get('shippingOptions') or [{}])[0].get('shippingCost',{})
    if p.get('currency')!='EUR' or s.get('currency')!='EUR': return None
    try: prix=float(p['value']); livraison=float(s['value'])
    except (KeyError,ValueError,TypeError): return None
    if not math.isfinite(prix) or not math.isfinite(livraison) or prix<=0 or livraison<0: return None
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


# Catalogue de références précises, sans prix inventés.
CATALOGUE = [
    ("Seiko","7T92-0BB0"), ("Seiko","7T34-6A00"),
    ("Seiko","H557-517A"), ("Seiko","0903-8120"),
    ("Seiko","7N00-5C20"), ("Seiko","5E61-5A10"),
    ("Omega","166.010"), ("Omega","168.005"),
    ("Omega","14700"), ("Omega","196.0267"),
]
import threading
import time
VERROU = threading.Lock()
VALEURS = {}
ALERTES = set()

def identique(titre, brand, ref):
    n = normaliser(titre)
    return (brand.lower() in n.split()
            and (' '+normaliser(ref)+' ') in (' '+n+' ')
            and not accessoire(titre) and not risque(titre)
            and not re.search(r'^(bracelet|cadran|mouvement|boitier|verre|boucle)\b',n))

def valeur_reference(brand, ref):
    q = brand + ' ' + ref
    ventes = rechercher_ventes_terminees(q)
    if ventes is None:
        return None
    prix = []
    vus = set()
    for v in ventes:
        ident = v.get('item_id')
        if not ident or ident in vus or not identique(v.get('title',''),brand,ref):
            continue
        if v.get('native_currency') != 'EUR' or v.get('native_price_estimated') is not False:
            continue
        try: p = float(v['native_price'])
        except (KeyError,ValueError,TypeError): continue
        if not math.isfinite(p) or p <= 0: continue
        vus.add(ident)
        prix.append(p)
    return dict(nombre=len(prix), prix=statistics.median(prix) if len(prix)>=3 else None,
                date=time.time())

@app.route('/lancer-chasse')
def lancer_chasse():
    if not VERROU.acquire(blocking=False):
        return jsonify(erreur='Chasse déjà en cours'),409
    try:
        return chasse_catalogue()
    finally:
        VERROU.release()

def chasse_catalogue():
    t,e=obtenir_jeton_ebay()
    if not t: return jsonify(erreur=e),502
    appels=0
    erreurs=[]
    bons=[]
    autres=[]
    trouves=0
    maintenant=time.time()
    # Une seule nouvelle estimation par lancement ; cache temporaire de 7 jours.
    for brand,ref in CATALOGUE:
        cle=brand+' '+ref
        v=VALEURS.get(cle)
        if v and maintenant-v['date']<7*86400: continue
        if appels>=1: break
        appels+=1
        v=valeur_reference(brand,ref)
        if v is None: erreurs.append(cle); break
        VALEURS[cle]=v
    for brand,ref in CATALOGUE:
        cle=brand+' '+ref
        v=VALEURS.get(cle)
        if not v or maintenant-v['date']>=7*86400 or v['prix'] is None: continue
        items=recherche_ebay(t,cle,30)
        if items is None: erreurs.append(cle); continue
        for i in items:
            a=convertir(i,'Montres')
            if not a or not identique(a['titre'],brand,ref): continue
            trouves+=1
            ratio=v['prix']/a['cout_total']
            if ratio<4: continue
            ident=i.get('itemId') or a['lien']
            if ident in ALERTES: continue
            a.update(prix_revente_median=round(v['prix'],2),multiple=round(ratio,2),
                     nombre_comparables=v['nombre'],classement='À saisir',
                     verification_manuelle_requise=True)
            bons.append(a)
            if envoyer_telegram(f"🔎 X{ratio:.2f} potentiel — vérifier état et authenticité\n{a['titre']}\nAchat livré : {a['cout_total']} €\nMédiane : {v['prix']:.2f} € ({v['nombre']} ventes)\n{a['lien']}"):
                ALERTES.add(ident)
    return jsonify(version='moteur-v4-catalogue',annonces_trouvees=trouves,
                   requetes_compsapi=appels,references_en_cache=len(VALEURS),
                   references_validees=sum(v['prix'] is not None for v in VALEURS.values()),
                   a_saisir=bons,erreurs=erreurs,
                   limitation='Catalogue pilote montres uniquement; cache non persistant')

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT','10000')))
