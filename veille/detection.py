"""Regroupe les titres par sujet et repère ceux qui montent. Aucune IA."""
import math
import re
import unicodedata
from collections import Counter, defaultdict

VIDES = set("""les des une dans pour par sur avec sans est sont ete etre avoir ont aux ces ses son leur leurs plus moins
que qui quoi dont mais pas car donc ils elle elles nous vous notre votre cette comme tout tous toute toutes fait faire
apres avant entre vers chez sous deux trois ans jour jours annee annees video direct france francais francaise francaises
selon face contre lors encore aussi tres bien peut veut doit faut alors quand comment pourquoi voici voila the and for
2025 2026 2027 decembre janvier fevrier mars avril mai juin juillet aout septembre octobre novembre lundi mardi mercredi
jeudi vendredi samedi dimanche nouveau nouvelle nouveaux nouvelles grand grande petit premier premiere depuis jusqu
autour parce cela ceux celle celui meme autre autres pres vie monde lien bio article http https www com""".split())


def simplifier(texte):
    texte = unicodedata.normalize("NFKD", texte.lower().replace("’", "'").replace("œ", "oe"))
    return "".join(c for c in texte if not unicodedata.combining(c))


def mots(texte):
    texte = re.sub(r"https?://\S+", " ", simplifier(texte))
    sortie = []
    for m in re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", texte):
        if len(m) < 3 or m in VIDES or (m.isdigit() and len(m) < 4):
            continue
        sortie.append(m[:-1] if len(m) > 4 and m[-1] in "sx" else m)
    return sortie


def contient(texte, termes):
    texte = " " + re.sub(r"[^\w'!:-]+", " ", simplifier(texte)) + " "
    return sum(1 for t in termes if " " + t in texte)


def theme_de(titres, themes):
    """Thème majoritaire du sujet, 'écologie' à défaut, None hors sujet."""
    votes, eco = Counter(), 0
    for t in titres:
        for nom, termes in themes["themes"].items():
            if contient(t, termes):
                votes[nom] += 1
        eco += bool(contient(t, themes["ecologie"]))
    if votes:
        nom, n = votes.most_common(1)[0]
        if n * 2 > len(titres):
            return nom
    return "écologie" if eco * 2 >= len(titres) else None


def cosinus(a, b):
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b[m] for m, v in a.items() if m in b)


def normer(v):
    n = math.sqrt(sum(x * x for x in v.values())) or 1
    return {m: x / n for m, x in v.items()}


def vecteurs(elements):
    listes = [set(mots(e["titre"])) for e in elements]
    freq = Counter(m for l in listes for m in l)
    n = len(elements)
    return [normer({m: math.log((n + 1) / freq[m]) for m in l}) for l in listes]


def regrouper(elements, vects, seuil):
    """Chaque élément rejoint le sujet le plus proche, ou en ouvre un."""
    groupes, index = [], defaultdict(set)
    for i in sorted(range(len(elements)), key=lambda i: elements[i]["date"]):
        v = vects[i]
        if len(v) < 2:
            continue
        candidats = Counter(g for m in v for g in index[m])
        meilleur, score = None, seuil
        for g, communs in candidats.items():
            if communs >= 2:
                s = cosinus(v, groupes[g]["centre"])
                if s >= score:
                    meilleur, score = g, s
        if meilleur is None:
            meilleur = len(groupes)
            groupes.append({"somme": Counter(), "membres": []})
        g = groupes[meilleur]
        g["membres"].append(i)
        g["somme"].update(v)
        g["centre"] = normer(dict(g["somme"].most_common(25)))
        for m in v:
            index[m].add(meilleur)
    return groupes


def sujets_par_terme(elements, vects, debut, reglages, themes, recul):
    """Un même sujet s'écrit de mille façons. On cherche donc aussi un mot rare repris soudain
    par plusieurs comptes, ou un mot des thèmes (« DPE », « A69 ») repris soudain par la presse."""
    a = reglages["alerte"]
    des_themes = {t.strip() for termes in themes["themes"].values() for t in termes}
    par_mot = defaultdict(list)
    for i, v in enumerate(vects):
        for m in v:
            par_mot[m].append(i)
    jours = (debut - min(e["date"] for e in elements)) / 86400
    plafond = max(12, len(elements) * 0.03)
    sortie = []
    for m, idx in par_mot.items():
        if len(m) <= 4 and m not in des_themes:
            continue
        recents = [i for i in idx if elements[i]["date"] >= debut]
        moyenne = (len(idx) - len(recents)) / max(jours, 1)
        if len(recents) > plafond or len(recents) < 2 * moyenne:
            continue
        qui = {g: {elements[i]["qui"] for i in recents if elements[i]["genre"] == g} for g in ("compte", "media")}
        par_comptes = len(qui["compte"]) >= a["comptes_min"]
        # La presse a besoin de quelques jours de recul pour distinguer un pic du bruit habituel.
        par_presse = m in des_themes and recul >= 3 and len(qui["media"]) >= a["medias_min"]
        if par_comptes or par_presse:
            somme = Counter()
            for i in recents:
                somme.update(vects[i])
            sortie.append({"membres": [i for i in idx if elements[i]["date"] >= debut - 86400],
                           "centre": normer(dict(somme.most_common(25)))})
    return sortie


def analyser(elements, maintenant, reglages, themes, alertes_passees=(), recul=0):
    """recul : nombre de jours depuis le premier passage du robot."""
    a, d = reglages["alerte"], reglages["detection"]
    elements = [e for e in elements if e["date"] <= maintenant + 3600
                and not contient(e["titre"], themes["exclure"])
                and not (e["genre"] == "media" and contient(e["qui"], themes["medias_exclus"]))]
    if not elements:
        return []
    debut = maintenant - 86400
    vects = vecteurs(elements)
    # Un sujet se juge sur 48 h : les 24 dernières heures face aux 24 précédentes.
    idx = [i for i, e in enumerate(elements) if e["date"] >= debut - 86400]
    groupes = regrouper([elements[i] for i in idx], [vects[i] for i in idx], d["similarite"])
    for g in groupes:
        g["membres"] = [idx[k] for k in g["membres"]]
    groupes += sujets_par_terme(elements, vects, debut, reglages, themes, recul)

    sujets = []
    for g in groupes:
        membres = [elements[i] for i in g["membres"]]
        recents = [e for e in membres if e["date"] >= debut]
        if not recents:
            continue
        medias = {simplifier(e["qui"]): e["qui"] for e in recents if e["genre"] == "media"}
        comptes = sorted({e["qui"] for e in recents if e["genre"] == "compte"})
        nationaux = [m for m in medias if re.sub(r"\.(fr|com)$", "", m) in themes["nationaux"] or m in themes["nationaux"]]
        avant = sum(1 for e in membres if debut - 86400 <= e["date"] < debut)
        croissance = len(recents) / (avant + 1)
        actifs = sum(1 for e in recents if e["date"] >= maintenant - d["actif_heures"] * 3600)
        theme = theme_de([e["titre"] for e in recents], themes)
        dans_theme = theme in themes["themes"]
        c_min = a["comptes_min"] if dans_theme else a["hors_theme_comptes_min"]
        m_min = a["medias_min"] if dans_theme else a["hors_theme_medias_min"]
        fort = len(comptes) >= c_min or (len(medias) >= m_min and len(nationaux) >= a["medias_nationaux_min"])
        ordre = sorted((i for i in g["membres"] if elements[i]["date"] >= debut),
                       key=lambda i: -cosinus(vects[i], g["centre"]))
        titres_vus, liens = set(), []
        # Trois liens de sources différentes, dont un post si possible.
        ordre_liens = sorted(ordre, key=lambda i: elements[i]["genre"] != "compte")[:1] + ordre
        for i in ordre_liens:
            e = elements[i]
            if e["qui"] not in titres_vus and e["url"]:
                titres_vus.add(e["qui"])
                liens.append({"qui": e["qui"], "titre": e["titre"][:140], "url": e["url"]})
            if len(liens) == 3:
                break
        presse = [i for i in ordre if elements[i]["genre"] == "media"]
        principal = elements[(presse or ordre)[0]]["titre"][:140]
        deja = any(cosinus(g["centre"], p["centre"]) >= 0.4 for p in alertes_passees
                   if p["date"] >= maintenant - d["silence_jours"] * 86400)
        sujets.append({
            "titre": principal, "theme": theme, "medias": len(medias), "nationaux": len(nationaux),
            "comptes": comptes, "croissance": round(croissance, 1), "actifs": actifs, "liens": liens,
            "centre": {m: round(x, 3) for m, x in g["centre"].items()},
            "score": round((len(medias) + 3 * len(comptes)) * min(croissance, 4) * (1.5 if dans_theme else 1), 1),
            "alerte": bool(theme and fort and not deja and actifs and croissance >= d["croissance_min"]),
        })
    sujets.sort(key=lambda s: (-s["alerte"], -s["score"]))
    uniques = []
    for s in sujets:
        if all(cosinus(s["centre"], u["centre"]) < 0.4 for u in uniques):
            uniques.append(s)
        if len(uniques) == 30:
            break
    return uniques
