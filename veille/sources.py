"""Collecte : flux RSS, Google Actualités, YouTube, Bluesky, Instagram. Aucune IA."""
import email.utils
import hashlib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

AGENT = "Mozilla/5.0 (compatible; veille-ecologie/1.0)"
GRAPH = "https://graph.facebook.com/v27.0/"
TAILLE_MAX = 5_000_000


class ErreurSource(Exception):
    """Message sans adresse, pour ne jamais écrire un jeton dans les journaux."""


def telecharger(url, essais=2):
    for essai in range(essais):
        try:
            requete = urllib.request.Request(
                url, headers={"User-Agent": AGENT, "Accept-Language": "fr-FR,fr;q=0.9",
                              "Cookie": "SOCS=CAI"})
            with urllib.request.urlopen(requete, timeout=20) as reponse:
                return reponse.read(TAILLE_MAX)
        except urllib.error.HTTPError as e:
            if e.code < 500 or essai == essais - 1:
                detail = ""
                if url.startswith(GRAPH):
                    try:
                        detail = " : " + json.loads(e.read())["error"]["message"][:200]
                    except (ValueError, KeyError, TypeError):
                        pass
                raise ErreurSource(f"HTTP {e.code}{detail}") from None
        except Exception as e:  # réseau coupé, délai dépassé, réponse tronquée
            if essai == essais - 1:
                raise ErreurSource(type(e).__name__) from None
        time.sleep(1)


def lire_date(texte):
    if not texte:
        return None
    texte = texte.strip()
    try:
        d = datetime.fromisoformat(texte)
    except ValueError:
        try:
            d = email.utils.parsedate_to_datetime(texte)
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def nettoyer(texte, longueur=400):
    texte = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(texte or "")))
    return re.sub(r"\s+", " ", texte).strip()[:longueur]


def element(genre, qui, titre, url, date, reseau):
    cle = hashlib.sha1(f"{qui}|{titre.lower()}".encode()).hexdigest()[:16]
    return {"id": cle, "genre": genre, "qui": qui, "titre": titre, "url": url,
            "date": date, "reseau": reseau}


def _nom(balise):
    return balise.rsplit("}", 1)[-1]


def lire_flux(donnees):
    """RSS, RDF ou Atom -> [(titre, url, date, source)]"""
    try:
        racine = ET.fromstring(donnees.lstrip())
    except ET.ParseError:
        raise ErreurSource("flux illisible") from None
    for noeud in racine.iter():
        if _nom(noeud.tag) not in ("item", "entry"):
            continue
        champs, lien = {}, ""
        for enfant in noeud:
            nom = _nom(enfant.tag)
            if nom == "link" and enfant.get("href"):
                if enfant.get("rel", "alternate") == "alternate":
                    lien = enfant.get("href")
            else:
                champs.setdefault(nom, enfant.text or "")
        date = lire_date(champs.get("pubDate") or champs.get("published")
                         or champs.get("date") or champs.get("updated"))
        titre = nettoyer(champs.get("title"), 250)
        if titre and date:
            yield titre, lien or champs.get("link", "").strip(), date, nettoyer(champs.get("source"), 80)


def presse_flux(source):
    return [element("media", source["nom"], t, u, d, "presse")
            for t, u, d, _ in lire_flux(telecharger(source["url"]))]


def google_actualites(recherche):
    q = urllib.parse.quote(f"{recherche['mots']} when:1d")
    url = f"https://news.google.com/rss/search?q={q}&hl=fr&gl=FR&ceid=FR:fr"
    sortie = []
    for titre, lien, date, media in lire_flux(telecharger(url)):
        if not media:
            continue
        if titre.endswith(" - " + media):
            titre = titre[: -len(media) - 3]
        sortie.append(element("media", media, titre, lien, date, "presse"))
    return sortie


def youtube(compte, cache):
    adresse = compte["youtube"]
    if adresse.startswith("UC"):
        cache[adresse] = adresse
    if adresse not in cache:
        page = telecharger("https://www.youtube.com/" + urllib.parse.quote(adresse, safe="@")).decode("utf-8", "replace")
        m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', page) \
            or re.search(r'"externalId":"(UC[\w-]{22})"', page)
        if not m:
            raise ErreurSource("chaîne introuvable")
        cache[adresse] = m.group(1)
    donnees = telecharger("https://www.youtube.com/feeds/videos.xml?channel_id=" + cache[adresse], essais=3)
    return [element("compte", compte["nom"], t, u, d, "YouTube") for t, u, d, _ in lire_flux(donnees)]


def bluesky(compte):
    q = urllib.parse.urlencode({"actor": compte["bluesky"], "filter": "posts_no_replies", "limit": 30})
    donnees = json.loads(telecharger("https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?" + q))
    sortie = []
    for entree in donnees.get("feed", []):
        if entree.get("reason"):  # repartage
            continue
        post = entree["post"]
        texte = post["record"].get("text", "")
        carte = (post.get("embed") or {}).get("external") or {}
        texte = nettoyer(f"{texte} {carte.get('title', '')}")
        date = lire_date(post["record"].get("createdAt"))
        if texte and date:
            lien = f"https://bsky.app/profile/{compte['bluesky']}/post/{post['uri'].rsplit('/', 1)[-1]}"
            sortie.append(element("compte", compte["nom"], texte, lien, date, "Bluesky"))
    return sortie


def instagram(compte, ig_id, jeton):
    champs = (f"business_discovery.username({compte['instagram']})"
              "{media.limit(6){caption,timestamp,permalink}}")
    q = urllib.parse.urlencode({"fields": champs, "access_token": jeton})
    donnees = json.loads(telecharger(f"{GRAPH}{ig_id}?{q}"))
    sortie = []
    for media in donnees["business_discovery"].get("media", {}).get("data", []):
        texte, date = nettoyer(media.get("caption")), lire_date(media.get("timestamp"))
        if texte and date:
            sortie.append(element("compte", compte["nom"], texte, media.get("permalink", ""), date, "Instagram"))
    return sortie


def collecter(comptes, presse, cache_youtube, ig_id="", ig_jeton=""):
    taches = []
    for f in presse.get("flux", []):
        taches.append((f"presse {f['nom']}", presse_flux, (f,)))
    for i, r in enumerate(presse.get("recherche", []), 1):
        taches.append((f"Google Actualités {i} ({r['theme']})", google_actualites, (r,)))
    for c in comptes:
        if c.get("flux"):
            taches.append((f"site {c['nom']}", lambda c=c: [
                element("compte", c["nom"], t, u, d, "site")
                for t, u, d, _ in lire_flux(telecharger(c["flux"]))], ()))
        if c.get("youtube"):
            taches.append((f"YouTube {c['nom']}", youtube, (c, cache_youtube)))
        if c.get("bluesky"):
            taches.append((f"Bluesky {c['nom']}", bluesky, (c,)))
        if c.get("instagram") and ig_id and ig_jeton:
            taches.append((f"Instagram {c['nom']}", instagram, (c, ig_id, ig_jeton)))

    def lancer(tache):
        nom, f, args = tache
        try:
            r = f(*args)
            return nom, r, None if r else "aucun contenu"
        except ErreurSource as e:
            return nom, [], str(e)
        except Exception as e:  # format inattendu : une source en panne n'arrête pas les autres
            return nom, [], type(e).__name__

    elements, bilan = [], []
    with ThreadPoolExecutor(6) as groupe:
        for nom, trouves, erreur in groupe.map(lancer, taches):
            elements += trouves
            bilan.append((nom, len(trouves), erreur))
    return elements, bilan
