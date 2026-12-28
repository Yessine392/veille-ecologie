from datetime import timedelta


def _ligne(d):
    reserve = "" if d.get("certain", True) else ", date à confirmer"
    return f"- {d['jour']:%d/%m/%Y} : {d['titre']} ({', '.join(d['themes'])}{reserve})"


def point_du_lundi(dates, aujourd_hui, horizon):
    """Les dates des trois prochains mois, classées par potentiel de reprise."""
    a_venir = [d for d in dates if aujourd_hui <= d["jour"] <= aujourd_hui + timedelta(days=horizon)]
    a_venir.sort(key=lambda d: (-d["potentiel"], d["jour"]))
    return [_ligne(d) for d in a_venir[:8]]


def rappels(dates, aujourd_hui, delai, deja):
    """Rappel trois semaines avant ; rattrape les jours manqués sans jamais répéter."""
    sortie = []
    for d in dates:
        cle = f"{d['jour']}|{d['titre']}"
        if cle not in deja and timedelta(days=delai - 4) <= d["jour"] - aujourd_hui <= timedelta(days=delai):
            sortie.append((cle, _ligne(d)))
    return sortie
