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

def prix_natif_direct(vente):
    # CompsAPI omet le champ pour un prix lu dans l’annonce.
    return vente.get('native_price_estimated', False) is False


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
        (estimes if not prix_natif_direct(v) else fiables).append(p)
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
        r = requests.get('https://api.compsapi.com/v1/sold', headers={'X-API-Key':cle}, params=dict(q=recherche,days=1095,site='FR',native_price=1,best_offer=1,size=20), timeout=30)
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


import threading
import time
VERROU = threading.Lock()
VALEURS = {}
VERSION_ESTIMATION = 10
ALERTES = set()
CATALOGUE = [
 ('Montres','Seiko','7T34-6A00'), ('Jouets','Lego','60007'),
 ('Argenterie','Christofle','Marly'), ('Antiquités','Baccarat','Harcourt'),
 ('Tableaux','Vasarely','serigraphie'), ('Collections','France','5 francs semeuse argent'),
 ('Montres','Omega','166.010'), ('Jouets','Lego','6285'),
 ('Argenterie','Christofle','Malmaison'), ('Antiquités','Daum','Nancy'),
 ('Argenterie','Christofle','Rubans'), ('Antiquités','Baccarat','Massena'), ('Tableaux','Buffet','lithographie'), ('Collections','France','10 francs hercule argent'), ('Montres','Seiko','7T92-0BB0'), ('Montres','Omega','168.005'),
]
# V6 : recherche large puis calibration des candidats identifiables.
import datetime

def identite(a):
    n=normaliser(a['titre']); cat=a['categorie']
    if risque(n) or accessoire(n) or re.search(r'^(bracelet|cadran|mouvement|boitier|verre|boucle|notice|tete|piece|boite)\b',n) and cat!='Collections': return None
    if re.search(r'\b(sans moteur|sans mouvement|lot de pieces|compatible|replique|copie|vide|only|incomplete)\b',n): return None
    if cat=='Montres':
        b=marque(n); r=reference(a['titre'])
        if len(b)==1 and r: return (cat,next(iter(b)),r)
        for c,b,r in CATALOGUE:
            if c==cat and identique(n,b,r): return c,b,r
    if cat=='Jouets' and 'lego' in n.split():
        r=re.search(r'\b(?:set |ref |lego )?(\d{4,5})\b',n)
        if r and re.search(r'\b(set|complet|scelle|construction|boite)\b',n) and not lego_piece(n): return cat,'lego',r.group(1)
    for c,b,r in CATALOGUE:
        if c==cat and identique(n,b,r): return c,b,r
    return None

def lego_piece(n):
    return bool(re.search(r'\b(minifig\w*|figurine\w*|brique\w*|piece\w*|tete|notice|instructions?|vrac|liftarm|axe|axle|bras|boite vide|sticker\w*|autocollant\w*)\b',n))

def identique(titre, brand, ref):
    n=normaliser(titre)
    if brand.lower()=='lego' and lego_piece(n): return False
    return brand.lower() in n.split() and (' '+normaliser(ref)+' ') in (' '+n+' ') and not accessoire(n) and not risque(n) and not re.search(r'\b(replica|replique|copie|compatible|incomplet|notice|instructions|minifig|figurine|boite vide|for parts)\b',n) and not re.search(r'^(bracelet|cadran|mouvement|boitier|verre|boucle|tete|piece)\b',n)

def valeur_reference(brand,ref):
    # Le workflow existant neutralise cette fonction après le premier appel quotidien.
    cle=os.getenv('COMPSAPI_KEY')
    if not cle: return None
    try:
        u=requests.get('https://api.compsapi.com/v1/usage',headers={'X-API-Key':cle},timeout=10)
        u.raise_for_status(); d=u.json()
        if int(d['monthly_used'])>=int(d['monthly_quota'])-50: return None
    except (requests.RequestException,ValueError,KeyError,TypeError): return None
    ventes=rechercher_ventes_terminees(brand+' '+ref)
    if ventes is None: return None
    prix=[]; approximatifs=[]; vus=set()
    diagnostic=dict(recues=len(ventes),identite=0,devise=0,prix_invalide=0,doublon=0)
    for v in ventes:
        i=v.get('item_id')
        if not i or i in vus: diagnostic['doublon']+=1; continue
        if not identique(v.get('title',''),brand,ref): diagnostic['identite']+=1; continue
        if v.get('native_currency')!='EUR': diagnostic['devise']+=1; continue
        try: p=float(v['native_price'])
        except (KeyError,ValueError,TypeError): diagnostic['prix_invalide']+=1; continue
        if not math.isfinite(p) or p<=0: diagnostic['prix_invalide']+=1; continue
        vus.add(i)
        if prix_natif_direct(v): prix.append(p)
        else: approximatifs.append(p)
    prix.sort(); approximatifs.sort()
    base=prix if len(prix)>=3 else sorted(prix+approximatifs)
    prudent=base[(len(base)-1)//4] if base else None
    if prudent is not None and len(prix)<3: prudent*=0.8
    print(dict(reference=brand+' '+ref,diagnostic=diagnostic,prix_directs=prix,prix_estimes=approximatifs,exemples=[v.get('title','') for v in ventes[:3]]),flush=True)
    return dict(nombre=len(prix),prix=statistics.median(base) if base else None,prudent=prudent,date=time.time(),estimes=len(approximatifs),version=VERSION_ESTIMATION,diagnostic=diagnostic)

@app.route('/lancer-chasse')
def lancer_chasse(): return jsonify(message='Chasse reservee a GitHub Actions'),403

def chasse_catalogue():
    t,e=obtenir_jeton_ebay()
    if not t: print({'erreur':e},flush=True); return jsonify(erreur=e),502
    erreurs=[]; annonces={}; groupes={}; autres=[]; bons=[]; maintenant=time.time()
    for cat,q in RECHERCHES:
        items=recherche_ebay(t,q,50)
        if items is None: erreurs.append(q); continue
        for i in items:
            a=convertir(i,cat)
            if not a: continue
            ident=i.get('itemId') or a['lien']; annonces[ident]=a
    for ident,a in annonces.items():
        k=identite(a)
        if k:
            cat,b,r=k; cle=b.lower()+' '+r.upper(); groupes.setdefault(cle,[]).append((ident,a,b,r))
    # Les candidats réellement disponibles et peu coûteux passent avant les références théoriques.
    ordre=sorted(groupes,key=lambda k:(not any(x[2].lower() in ('omega','longines','seiko','lego','cartier','zenith') for x in groupes[k]),-len(groupes[k]),min(x[1]['cout_total'] for x in groupes[k])))
    # Tour de rôle entre catégories, puis priorité aux références reconnues.
    files={c:[] for c in CLES}
    for k in ordre:
        files[groupes[k][0][1]['categorie']].append(k)
    ordre=[]
    while any(files.values()):
        for f in files.values():
            if f: ordre.append(f.pop(0))
    appels=0
    budget=max(0,min(15,int(os.getenv("BUDGET_CHASSE","0"))))
    for k in ordre:
        if appels>=budget: break
        v=VALEURS.get(k)
        if v and v.get('version')==VERSION_ESTIMATION and maintenant-v['date']<(30 if v.get('nombre',0)>=3 else 3)*86400: continue
        _,a,b,r=groupes[k][0]; appels+=1; v=valeur_reference(b,r)
        if v is not None: VALEURS[k]=v
        if v is None: break
    for k,g in groupes.items():
        v=VALEURS.get(k)
        if not v or v.get('version')!=VERSION_ESTIMATION or maintenant-v['date']>30*86400 or not v.get('prudent') or v['nombre']+v.get('estimes',0)<3: continue
        for ident,a,b,r in g:
            ratio=v['prudent']/a['cout_total']
            if ratio<4: continue
            a.update(multiple=round(ratio,2),prix_revente_prudent=v['prudent'],prix_revente_median=v['prix'],nombre_comparables=v['nombre']+v.get('estimes',0),comparables_non_estimes=v['nombre'],verification_manuelle_requise=True)
            try:
                taux=float(os.getenv('FRAIS_VENTE_TAUX','15')); frais=float(os.getenv('AUTRES_FRAIS','0'))
                a['benefice_net_estime']=round(v['prudent']*(1-taux/100)-a['cout_total']-frais,2)
            except ValueError: a['benefice_net_estime']=None
            if not a.get('benefice_net_estime') or a['benefice_net_estime']<=0: continue
            if v['nombre']<3 or a['categorie'] not in ('Montres','Jouets'):
                autres.append(a)
                if a['nombre_comparables']>=3 and a['benefice_net_estime']>=20 and ident not in ALERTES:
                    if envoyer_telegram(f"🟠 À ÉTUDIER — x{ratio:.2f} indicatif, prix estimés ou modèle à vérifier\n{a['titre']}\nAchat livré : {a['cout_total']} EUR\nRevente prudente : {v['prudent']:.2f} EUR\n{a['nombre_comparables']} comparables — vérifier état, authenticité et modèle exact\n{a['lien']}"): ALERTES.add(ident)
                continue
            bons.append(a)
            if ident not in ALERTES and envoyer_telegram(f"🔎 X{ratio:.2f} potentiel — contrôle obligatoire\n{a['titre']}\nAchat livré : {a['cout_total']} EUR\nRevente prudente : {v['prudent']} EUR ({v['nombre']} ventes)\nBénéfice estimé : {a['benefice_net_estime']} EUR\n{a['lien']}"): ALERTES.add(ident)
    resultat=dict(version='moteur-v11.1',annonces_trouvees=len(annonces),categories={c:sum(a['categorie']==c for a in annonces.values()) for c in CLES},requetes_tentees=appels,references_identifiees=len(groupes),references_en_cache=len(VALEURS),references_validees=sum(v.get('version')==VERSION_ESTIMATION and v['nombre']>=3 for v in VALEURS.values()),references_estimables=sum(v.get('version')==VERSION_ESTIMATION and v.get('nombre',0)+v.get('estimes',0)>=3 and bool(v.get('prudent')) for v in VALEURS.values()), references_sans_prix=sum(not v.get('prudent') for v in VALEURS.values()), a_saisir=bons,opportunites_a_etudier=autres,erreurs=erreurs)
    print(resultat,flush=True); return jsonify(resultat)

# Exécution autonome, désactivée par défaut.
import json
from pathlib import Path
import fcntl
ETAT = {'statut': 'desactive'}

def sauvegarder(p, d):
    tmp = p.with_suffix('.tmp')
    with tmp.open('w') as f:
        json.dump(d, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, p)

def cycle(p):
    d = json.loads(p.read_text()) if p.exists() else {}
    VALEURS.clear(); VALEURS.update(d.get('valeurs', {}))
    ALERTES.clear(); ALERTES.update(d.get('alertes', []))
    jour = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    used = int(d.get('used', 0)) if d.get('jour') == jour else 0
    budget = max(0, min(3, 30-used))
    os.environ['BUDGET_CHASSE'] = str(budget)
    # Réserver les crédits avant les appels, y compris en cas de panne.
    d.update(jour=jour, used=used+budget)
    sauvegarder(p, d)
    try:
        with app.app_context():
            r = chasse_catalogue()
            if isinstance(r, tuple): raise RuntimeError('Echec eBay')
            resultat = r.get_json()
        d['used'] = used + min(budget, int(resultat['requetes_tentees']))
        ETAT.update(statut='ok', erreur=None, dernier_resultat=resultat, credits_reserves=d['used'], dernier_cycle=time.time())
    finally:
        d.update(valeurs=VALEURS, alertes=sorted(ALERTES))
        sauvegarder(p,d)

def boucle_autonome():
    dossier = Path(os.getenv('CATALOGUE_DIR','/var/data'))
    try:
        if not dossier.is_mount():
            raise RuntimeError('Disque persistant non monte')
        with (dossier/'chasseur.lock').open('a') as verrou:
            fcntl.flock(verrou, fcntl.LOCK_EX | fcntl.LOCK_NB)
            while True:
                debut = time.monotonic()
                try: cycle(dossier/'catalogue.json')
                except Exception as e:
                    ETAT.update(statut='erreur', erreur=type(e).__name__)
                    print('Erreur chasse autonome:', type(e).__name__, flush=True)
                sauvegarder(dossier/'etat.json', ETAT)
                time.sleep(max(30,300-(time.monotonic()-debut)))
    except Exception as e:
        ETAT.update(statut='bloque', erreur=str(e))

@app.route('/etat-chasseur')
def etat_chasseur():
    etat = dict(ETAT)
    try:
        etat = json.loads((Path(os.getenv('CATALOGUE_DIR','/var/data'))/'etat.json').read_text())
    except (OSError, ValueError): pass
    r = etat.get('dernier_resultat', {})
    statut = 'desactive' if os.getenv('CHASSE_AUTONOME') != '1' else etat.get('statut','demarrage')
    if statut == 'ok' and time.time()-etat.get('dernier_cycle',0)>900: statut='retard'
    return jsonify(statut=statut, erreur=etat.get('erreur'), dernier_cycle=etat.get('dernier_cycle'),
        credits_reserves=etat.get('credits_reserves'),
        dernier_resultat={k:v for k,v in r.items() if k not in ('a_saisir','opportunites_a_etudier')},
        alertes_x4=len(r.get('a_saisir',[])), a_etudier=len(r.get('opportunites_a_etudier',[])))

if os.getenv('CHASSE_AUTONOME') == '1':
    threading.Thread(target=boucle_autonome, daemon=True).start()

if __name__=='__main__': app.run(host='0.0.0.0',port=int(os.getenv('PORT','10000')))

