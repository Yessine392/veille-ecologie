"""python -m veille : collecte, détecte, puis réveille Claude seulement s'il y a quelque chose à dire."""
import json
import os
import sys
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import calendrier, detection, sources

RACINE = Path(__file__).resolve().parent.parent
ETAT = Path(os.environ.get("VEILLE_ETAT", RACINE / "etat")) / "etat.json"


def config(nom):
    with open(RACINE / "config" / f"{nom}.toml", "rb") as f:
        return tomllib.load(f)


def message_alerte(s):
    raison = []
    if s["medias"]:
        raison.append(f"{s['medias']} médias")
    if s["comptes"]:
        raison.append(f"{len(s['comptes'])} compte(s) suivis ({', '.join(s['comptes'][:4])})")
    lignes = [f"ALERTE ({s['theme']}) : {s['titre']}",
              f"Raison : {' et '.join(raison)} en 24 h, activité x{s['croissance']}."]
    return "\n".join(lignes + [f"- {l['qui']} : {l['titre']} {l['url']}" for l in s["liens"]])


def decider(etat, sujets, dates, reglages, ici):
    """Renvoie les messages à envoyer et note ce qui a été dit."""
    a, c = reglages["alerte"], reglages["calendrier"]
    jour = ici.date().isoformat()
    if not a["heure_debut"] <= ici.hour < a["heure_fin"]:
        return []
    messages = []
    faites = [x for x in etat["alertes"] if x["jour"] == jour]
    for s in [s for s in sujets if s["alerte"]][: max(0, a["par_jour_max"] - len(faites))]:
        messages.append(message_alerte(s))
        etat["alertes"].append({"jour": jour, "date": ici.timestamp(), "titre": s["titre"], "centre": s["centre"]})
    for cle, ligne in calendrier.rappels(dates, ici.date(), c["rappel_jours"], etat["rappels"]):
        messages.append("RAPPEL, dans trois semaines :\n" + ligne)
        etat["rappels"].append(cle)
    if ici.weekday() == 0 and etat.get("lundi") != jour:
        lignes = calendrier.point_du_lundi(dates, ici.date(), c["horizon_jours"])
        if lignes:
            messages.append("POINT DU LUNDI, dates des 3 prochains mois :\n" + "\n".join(lignes))
        etat["lundi"] = jour
    if ici.hour >= a["heure_bilan"] and etat.get("bilan") != jour:
        etat["bilan"] = jour
        if not any(x["jour"] == jour for x in etat["alertes"]):
            tete = next((s for s in sujets if s["theme"]), None)
            suite = f" Sujet le plus actif : {tete['titre']} ({tete['medias']} médias)." if tete else ""
            messages.append("BILAN DU SOIR : aucun sujet n'a franchi le seuil aujourd'hui." + suite)
    return messages


def envoyer(texte):
    url, jeton = os.environ["CLAUDE_URL"].strip(), os.environ["CLAUDE_JETON"].strip()
    requete = urllib.request.Request(
        url, data=json.dumps({"text": texte}).encode(), method="POST",
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json",
                 "anthropic-version": "2026-10-21"})
    try:
        with urllib.request.urlopen(requete, timeout=30):
            return "envoyé"
    except urllib.error.HTTPError as e:
        raise SystemExit(f"Envoi à Claude refusé : HTTP {e.code}")


def main():
    # Un essai montre tout, n'envoie rien et ne note pas les alertes comme déjà dites.
    # Même chose tant que Claude n'est pas relié.
    essai = "--essai" in sys.argv or not (os.environ.get("CLAUDE_URL") and os.environ.get("CLAUDE_JETON"))
    reglages, themes = config("reglages"), config("themes")
    comptes, dates = config("comptes")["compte"], config("calendrier")["date"]
    etat = {"elements": [], "alertes": [], "rappels": [], "youtube": {}, "debut": time.time()}
    if ETAT.exists():
        etat.update(json.loads(ETAT.read_text("utf-8")))
    maintenant = time.time()
    ici = datetime.fromtimestamp(maintenant, ZoneInfo("Europe/Paris"))

    neufs, bilan = sources.collecter(comptes, config("presse"), etat["youtube"],
                                     os.environ.get("IG_ID", ""), os.environ.get("IG_JETON", ""))
    limite = maintenant - reglages["detection"]["memoire_jours"] * 86400
    connus = {e["id"]: e for e in etat["elements"]}
    for e in neufs:
        connus.setdefault(e["id"], e)
    etat["elements"] = [e for e in connus.values() if e["date"] >= limite]
    sujets = detection.analyser(etat["elements"], maintenant, reglages, themes, etat["alertes"],
                                 recul=(maintenant - etat["debut"]) / 86400)

    rapport = [f"# Veille du {ici:%d/%m/%Y à %H:%M}", "",
               f"{len(neufs)} contenus lus, {len(etat['elements'])} en mémoire.", "", "## Sources en erreur", ""]
    rapport += [f"- {n} : {e}" for n, _, e in bilan if e] or ["Aucune."]
    rapport += ["", "## Sujets les plus actifs", "", "| Alerte | Thème | Sujet | Médias (nationaux) | Comptes | Croissance |",
                "|---|---|---|---|---|---|"]
    for s in sujets[:15]:
        rapport.append(f"| {'oui' if s['alerte'] else ''} | {s['theme'] or 'hors sujet'} | {s['titre'].replace('|', '/')} "
                       f"| {s['medias']} ({s['nationaux']}) | {', '.join(s['comptes'])} | x{s['croissance']} |")
    if essai:
        rapport += ["", "## Détail des sources", ""] + [f"- {n} : {k}" for n, k, _ in bilan]

    lus = sum(k for _, k, _ in bilan)
    if lus:
        a_dire = json.loads(json.dumps(etat)) if essai else etat
        messages = decider(a_dire, sujets, dates, reglages, ici)
        if messages:
            texte = "\n\n".join(messages)
            # Envoi avant l'enregistrement : si l'envoi échoue, l'alerte repartira à l'heure suivante.
            statut = "essai, non envoyé" if essai else envoyer(texte)
            rapport += ["", f"## Message ({statut})", "", texte]
    etat["alertes"] = [x for x in etat["alertes"] if x["date"] >= maintenant - 30 * 86400]
    ETAT.parent.mkdir(parents=True, exist_ok=True)
    ETAT.write_text(json.dumps(etat, ensure_ascii=False), "utf-8")
    texte = "\n".join(rapport)
    print(texte)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(texte + "\n")
    if not lus:
        raise SystemExit("Aucune source n'a répondu.")


if __name__ == "__main__":
    main()
