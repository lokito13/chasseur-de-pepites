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
    return bool(re.search(r'\b(bracelet seul|bracelet pour|strap|boucle seule|cadran seul|mouvement seul|boitier seul|parts|piece detachee|facture|catalogue|boite vide)\b', n))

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
