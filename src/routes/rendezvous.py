"""Rendez-vous et file d'attente priorisée : E5, A4 (MongoDB source de vérité, Redis file du jour)."""
from datetime import date as Date
from typing import Literal, Optional

import redis as redis_lib
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..db import col, r, ser, to_dt, utcnow
from ..security import require

router = APIRouter(tags=["rendez-vous"])
TTL = 172800  # 2 jours


def file_key(centre, jour):
    return f"file:{centre}:{jour:%Y-%m-%d}"


def redis_score(priorite: str, dt) -> int:
    """Règle 3 : (0 si urgent, 1 sinon) * 10^13 + horodatage en ms."""
    prefixe = 0 if priorite == "urgent" else 1
    return prefixe * (10**13) + int(dt.timestamp() * 1000)


class RdvIn(BaseModel):
    patientId: str
    motif: str
    priorite: Literal["normale", "urgent"] = "normale"


@router.post("/rendezvous", status_code=201, summary="E5 - Enregistrer l'arrivée dans le centre du soignant (accueil)")
def creer(b: RdvIn, user=Depends(require("accueil"))):
    pat = col("patients").find_one({"_id": b.patientId}, {"nom": 1, "prenom": 1})
    if not pat:
        raise HTTPException(404, "Patient inconnu")
    centre_id = user["centre"]  # Règle 3 : centre du soignant connecté
    now = utcnow()
    rid = f"RDV-{now:%Y%m%d}-{now:%H%M%S}-{pat['_id'][-4:]}"
    nom = f"{pat['nom']} {pat['prenom']}"
    doc = {
        "_id": rid,
        "patient": {"id": pat["_id"], "nom": nom},
        "centre": centre_id,
        "date": to_dt(now.date()),
        "statut": "en_attente",
        "motif": b.motif,
        "priorite": b.priorite,
        "heureArrivee": now,
    }
    col("rendezvous").insert_one(doc)
    try:
        key = file_key(centre_id, now)
        p = r.pipeline()
        p.zadd(key, {rid: redis_score(b.priorite, now)})
        p.hset(f"rdv:{rid}", mapping={
            "patient": pat["_id"],
            "nom": nom,
            "motif": b.motif,
            "priorite": b.priorite,
        })
        p.expire(key, TTL)
        p.expire(f"rdv:{rid}", TTL)
        p.execute()
        doc["redis"] = True
    except redis_lib.RedisError:
        doc["redis"] = False
    return ser(doc)


@router.get("/centres/{cid}/file", summary="A4 - File d'attente du jour d'un centre (priorisée, avec motif)")
def file_attente(cid: str, jour: Optional[Date] = None,
                 user=Depends(require("accueil", "infirmier", "medecin"))):
    jour = jour or utcnow().date()
    try:
        ids = r.zrange(file_key(cid, jour), 0, -1)
        if ids:
            p = r.pipeline()
            for i in ids:
                p.hgetall(f"rdv:{i}")
            return {
                "source": "redis",
                "items": [{"id": i, **(d or {})} for i, d in zip(ids, p.execute())],
            }
    except redis_lib.RedisError:
        pass
    # Repli MongoDB trié par priorité ('urgent' avant 'normale') puis heure d'arrivée
    cur = col("rendezvous").find(
        {"centre": cid, "date": to_dt(jour), "statut": "en_attente"}
    ).sort([("priorite", -1), ("heureArrivee", 1)])
    return {"source": "mongo", "items": ser(list(cur))}


@router.post("/rendezvous/{rid}/prise-en-charge", summary="Prise en charge : statut, heureService, attenteMinutes")
def prise_en_charge(rid: str, user=Depends(require("infirmier", "medecin"))):
    res = col("rendezvous").update_one(
        {"_id": rid, "statut": "en_attente"},
        [{"$set": {
            "statut": "en_cours",
            "heureService": "$$NOW",
            "attenteMinutes": {"$round": [{"$divide": [{"$subtract": ["$$NOW", "$heureArrivee"]}, 60000]}, 0]},
        }}],
    )
    doc = col("rendezvous").find_one({"_id": rid})
    if not doc:
        raise HTTPException(404, "Rendez-vous inconnu")
    if res.modified_count == 0:
        raise HTTPException(409, "Ce rendez-vous n'est plus en attente")
    try:
        r.zrem(file_key(doc["centre"], doc["date"]), rid)
    except redis_lib.RedisError:
        pass
    return ser(doc)


@router.post("/rendezvous/{rid}/terminer", summary="Terminer le passage")
def terminer(rid: str, user=Depends(require("infirmier", "medecin"))):
    res = col("rendezvous").update_one({"_id": rid, "statut": "en_cours"}, {"$set": {"statut": "termine"}})
    if res.modified_count == 0:
        raise HTTPException(409, "Rendez-vous inconnu ou pas en cours")
    return {"id": rid, "statut": "termine"}
