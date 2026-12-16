"""Patients : dossier (A1), création (E1), recherche nom/téléphone, vaccinations par dose (E4, A3), audit (A5)."""
import re
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..db import col, full_name, new_id, ser, to_dt, utcnow
from ..security import log_access, require

router = APIRouter(prefix="/patients", tags=["patients"])


class ContactUrgenceIn(BaseModel):
    nom: str
    telephone: str


class PatientIn(BaseModel):
    nom: str
    prenom: str
    sexe: Literal["M", "F"]
    dateNaissance: date
    groupeSanguin: Optional[Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]] = None
    telephone: Optional[str] = None
    adresse: Optional[str] = None
    contactUrgence: Optional[ContactUrgenceIn] = None
    antecedents: list[str] = []
    allergies: list[str] = []
    centre: str


class VaccinationIn(BaseModel):
    vaccin: str                     # _id du vaccin
    dose: int = Field(1, ge=1)      # numéro de dose (ex: 1, 2)
    lot: str
    date: Optional[date] = None


@router.post("", status_code=201, summary="E1 - Créer un dossier (accueil seulement)")
def creer_patient(p: PatientIn, user=Depends(require("accueil"))):
    centre = col("centres").find_one({"_id": p.centre})
    if not centre:
        raise HTTPException(404, "Centre inconnu")
    doc = {
        "_id": new_id("PAT"), "nom": p.nom.upper(), "prenom": p.prenom, "sexe": p.sexe,
        "dateNaissance": to_dt(p.dateNaissance), "dateCreation": utcnow(),
        "antecedents": p.antecedents, "allergies": p.allergies,
        "creePar": user["_id"], "centre": p.centre, "aire": centre["aire"],
        "vaccinations": [],
    }
    if p.groupeSanguin:
        doc["groupeSanguin"] = p.groupeSanguin
    if p.telephone:
        doc["telephone"] = p.telephone
    if p.adresse:
        doc["adresse"] = p.adresse
    if p.contactUrgence:
        doc["contactUrgence"] = p.contactUrgence.model_dump()

    col("patients").insert_one(doc)
    log_access(doc["_id"], user, "creation")
    return ser(doc)


@router.get("", summary="Recherche par début de nom ou par téléphone (doublon)")
def chercher(
    nom: Optional[str] = Query(None, min_length=2),
    telephone: Optional[str] = Query(None, min_length=4),
    limit: int = Query(20, le=100),
    user=Depends(require("accueil", "infirmier", "medecin")),
):
    if not nom and not telephone:
        raise HTTPException(422, "Fournir 'nom' ou 'telephone'")
    filtre = {}
    if nom:
        filtre["nom"] = {"$regex": "^" + re.escape(nom.upper())}
    if telephone:
        filtre["telephone"] = telephone
    cur = col("patients").find(
        filtre, {"nom": 1, "prenom": 1, "telephone": 1, "dateNaissance": 1, "centre": 1}
    ).limit(limit)
    return ser(list(cur))


@router.get("/non-vaccines", summary="A3 - Patients non vaccinés contre une maladie")
def non_vaccines(maladie: str, limit: int = Query(50, le=500), skip: int = 0,
                 user=Depends(require("medecin", "infirmier"))):
    filtre = {"vaccinations.vaccin.maladie": {"$ne": maladie}}
    cur = col("patients").find(filtre, {"nom": 1, "prenom": 1, "centre": 1, "aire": 1}).skip(skip).limit(limit)
    return {"maladie": maladie, "patients": ser(list(cur))}


@router.get("/{pid}", summary="A1 - Dossier complet + vaccins à faire (l'accueil ne voit pas le médical)")
def dossier(pid: str, user=Depends(require("accueil", "infirmier", "medecin"))):
    projection = {"antecedents": 0, "allergies": 0, "vaccinations": 0} if user["role"] == "accueil" else None
    p = col("patients").find_one({"_id": pid}, projection)
    if not p:
        raise HTTPException(404, "Patient inconnu")
    if user["role"] != "accueil":
        recus = {v["vaccin"]["id"] for v in p.get("vaccinations", [])}
        tous_vaccins = list(col("vaccins").find())
        p["vaccinsAFaire"] = [v for v in tous_vaccins if v["_id"] not in recus]
    log_access(pid, user, "lecture")
    return ser(p)


@router.post("/{pid}/vaccinations", status_code=201, summary="E4 - Enregistrer une vaccination (infirmier)")
def vacciner(pid: str, b: VaccinationIn, user=Depends(require("infirmier"))):
    vac = col("vaccins").find_one({"_id": b.vaccin})
    if not vac:
        raise HTTPException(404, "Vaccin inconnu")
    entree = {
        "vaccin": {"id": vac["_id"], "nom": vac["nom"], "maladie": vac["maladieCible"]},
        "dose": b.dose,
        "centre": user["centre"],
        "date": to_dt(b.date) if b.date else utcnow(),
        "lot": body_lot if (body_lot := b.lot) else "",
        "infirmier": {"id": user["_id"], "nom": full_name(user)},
    }
    # Règle 1 : conflit 409 seulement si le couple (vaccin, dose) existe déjà
    res = col("patients").update_one(
        {
            "_id": pid,
            "vaccinations": {"$not": {"$elemMatch": {"vaccin.id": vac["_id"], "dose": b.dose}}},
        },
        {"$push": {"vaccinations": entree}},
    )
    if res.modified_count == 0:
        if not col("patients").find_one({"_id": pid}, {"_id": 1}):
            raise HTTPException(404, "Patient inconnu")
        raise HTTPException(409, f"Déjà vacciné contre ce vaccin pour la dose {b.dose}")
    log_access(pid, user, "modification")
    return ser(entree)


@router.get("/{pid}/audit", summary="A5 - Historique d'accès à un dossier (médecin)")
def historique(pid: str, limit: int = Query(50, le=500), user=Depends(require("medecin"))):
    cur = col("audits").find({"patient": pid}, {"_id": 0}).sort("date", -1).limit(limit)
    return list(cur)
