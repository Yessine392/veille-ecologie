import tomllib
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from veille import calendrier, detection, sources

CONFIG = Path(__file__).parent.parent / "config"
R, T = (tomllib.loads((CONFIG / f"{n}.toml").read_text("utf-8")) for n in ("reglages", "themes"))
MAINTENANT = 1_800_000_000


def el(qui, titre, heures, genre="media"):
    return sources.element(genre, qui, titre, "https://exemple.fr/" + qui, MAINTENANT - heures * 3600, "x")


FOND = [el(f"Journal {i}", t, 20 + i % 20) for i, t in enumerate([
    "La mairie de Dax rénove son marché couvert", "Un festival de jazz annoncé à Nevers",
    "Les huîtres se vendent bien cet hiver", "Nouvelle école primaire inaugurée à Vannes",
    *[f"Actualité numéro{i} commune{i} chantier{i} concert{i} budget{i}" for i in range(60)],
    "Le prix du beurre recule légèrement", "Un musée rouvre ses portes à Colmar"])]
MEDIAS = ["Le Monde", "Franceinfo", "Le Progrès", "La Dépêche", "Ouest-France"]
TITRES = ["Le Sénat supprime les zones à faibles émissions", "Zones à faibles émissions : le Sénat vote la suppression",
          "ZFE : le Sénat supprime les zones à faibles émissions", "Suppression des zones à faibles émissions votée au Sénat",
          "Zones à faibles émissions supprimées par le Sénat"]


def alertes(elements, passees=(), recul=0):
    return [s for s in detection.analyser(elements, MAINTENANT, R, T, passees, recul) if s["alerte"]]


class Detection(unittest.TestCase):
    def test_cinq_medias_declenchent(self):
        a = alertes(FOND + [el(m, t, i) for i, (m, t) in enumerate(zip(MEDIAS, TITRES))])
        self.assertEqual(len(a), 1)
        self.assertEqual((a[0]["theme"], a[0]["medias"], len(a[0]["liens"])), ("mobilités", 5, 3))

    def test_quatre_medias_ne_suffisent_pas(self):
        self.assertEqual(alertes(FOND + [el(m, t, 1) for m, t in list(zip(MEDIAS, TITRES))[:4]]), [])

    def test_sujet_local_ignore(self):
        self.assertEqual(alertes(FOND + [el(f"Gazette {i}", t, 1) for i, t in enumerate(TITRES)]), [])

    def test_trois_comptes_declenchent(self):
        posts = ["Il faut parler de la ligne Aubrac, ce train de nuit qu'on veut supprimer",
                 "Honte absolue : l'Aubrac, un train utile, sacrifié", "Sauvons le train Aubrac, signez la pétition"]
        self.assertEqual(len(alertes(FOND + [el(f"Compte {i}", p, 2, "compte") for i, p in enumerate(posts)])), 1)

    def test_une_personne_compte_une_fois(self):
        self.assertEqual(alertes(FOND + [el("Compte 1", t, i, "compte") for i, t in enumerate(TITRES)]), [])

    def test_mot_du_theme_repris_soudain(self):
        titres = ["DPE : votre chauffage électrique avantagé", "Ce que le nouveau DPE change pour les locataires",
                  "Propriétaires, le DPE évolue en janvier", "Réforme du DPE, des passoires sorties du classement",
                  "Pourquoi le calcul du DPE fait débat"]
        ancien = [el("Le Monde", "Un vieux titre sur les coquelicots", 24 * 6)]
        pic = FOND + ancien + [el(m, t, 2) for m, t in zip(MEDIAS, titres)]
        self.assertEqual(len(alertes(pic, recul=6)), 1)
        self.assertEqual(alertes(pic, recul=1), [])
        habituel = [el(f"J{j}{i}", f"{t} {j}", 24 * j + 2) for j in range(1, 7) for i, t in enumerate(titres)]
        self.assertEqual(alertes(FOND + habituel + [el(m, t, 2) for m, t in zip(MEDIAS, titres)], recul=6), [])

    def test_sujet_retombe(self):
        self.assertEqual(alertes(FOND + [el(m, t, 12) for m, t in zip(MEDIAS, TITRES)]), [])

    def test_pas_de_repetition(self):
        e = FOND + [el(m, t, 1) for m, t in zip(MEDIAS, TITRES)]
        s = alertes(e)[0]
        self.assertEqual(alertes(e, [{"date": MAINTENANT - 86400, "centre": s["centre"]}]), [])


class Sources(unittest.TestCase):
    def test_google_retire_le_nom_du_media(self):
        xml = (b"<rss><channel><item><title>Un titre - Le Monde</title><link>https://n.fr/1</link>"
               b"<pubDate>Mon, 28 Dec 2026 11:00:00 GMT</pubDate><source url='x'>Le Monde</source></item></channel></rss>")
        with mock.patch.object(sources, "telecharger", return_value=xml):
            e = sources.google_actualites({"mots": "x", "theme": "y"})[0]
        self.assertEqual((e["titre"], e["qui"]), ("Un titre", "Le Monde"))

    def test_panne_isolee(self):
        with mock.patch.object(sources, "telecharger", side_effect=sources.ErreurSource("HTTP 500")):
            e, bilan = sources.collecter([], {"flux": [{"nom": "A", "url": "x"}]}, {})
        self.assertEqual((e, bilan), ([], [("presse A", 0, "HTTP 500")]))


class Envois(unittest.TestCase):
    DATES = tomllib.loads((CONFIG / "calendrier.toml").read_text("utf-8"))["date"]

    def decider(self, etat, sujets, *quand):
        with mock.patch("sys.argv", ["x"]):
            from veille.__main__ import decider
        return decider(etat, sujets, self.DATES, R, datetime(*quand, tzinfo=ZoneInfo("Europe/Paris")))

    def etat(self):
        return {"alertes": [], "rappels": [], "lundi": None}

    def sujet(self, n):
        return {"alerte": True, "theme": "urbanisme", "titre": f"T{n}", "medias": 6, "comptes": [], "croissance": 2,
                "liens": [], "centre": {}}

    def test_deux_alertes_par_jour(self):
        etat = self.etat()
        self.assertEqual(len(self.decider(etat, [self.sujet(i) for i in range(4)], 2026, 12, 29, 9)), 2)
        self.assertEqual(self.decider(etat, [self.sujet(9)], 2026, 12, 29, 19), [])

    def test_silence_la_nuit(self):
        self.assertEqual(self.decider(self.etat(), [self.sujet(1)], 2026, 12, 29, 7), [])
        self.assertEqual(self.decider(self.etat(), [self.sujet(1)], 2026, 12, 29, 20), [])

    def test_bilan_du_soir_une_fois(self):
        etat = self.etat()
        self.assertEqual(len(self.decider(etat, [], 2026, 12, 29, 19)), 1)
        self.assertEqual(self.decider(etat, [], 2026, 12, 29, 19, 50), [])

    def test_point_du_lundi_une_fois(self):
        etat = self.etat()
        self.assertIn("POINT DU LUNDI", self.decider(etat, [], 2026, 12, 28, 8)[0])
        self.assertEqual(self.decider(etat, [], 2026, 12, 28, 9), [])

    def test_rappel_trois_semaines(self):
        r = calendrier.rappels(self.DATES, date(2027, 2, 6), 21, [])
        self.assertEqual(len(r), 1)
        self.assertIn("Salon de l'agriculture", r[0][1])


if __name__ == "__main__":
    unittest.main()
