"""Consultations rangées en paquets (patient, année) : A2, E2, E3."""
from datetime import date, datetime, timezone
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..db import MAX_BUCKET, col, full_name, new_id, ser, to_dt, utcnow
from ..security import log_access, require

router = APIRouter(prefix="/patients/{pid}/consultations", tags=["consultations"])

PathologieEnum = Literal[
    "paludisme", "bronchite", "gastro_enterite",
    "hypertension", "angine", "dermatose", "typhoide",
]


class PrescriptionItem(BaseModel):
    medicament: str
    posologie: str
    duree: str


class ConsultationIn(BaseModel):
    motif: str
    pathologie: Optional[PathologieEnum] = None
    notes: Optional[str] = None
    constantes: Optional[dict[str, Any]] = None
    prescription: list[PrescriptionItem] = []
    date: Optional[datetime] = None


class ConsultationUpdate(BaseModel):
    version: int                      # version lue par le client (verrouillage optimiste)
    motif: Optional[str] = None
    pathologie: Optional[PathologieEnum] = None
    notes: Optional[str] = None
    constantes: Optional[dict[str, Any]] = None
    prescription: Optional[list[PrescriptionItem]] = None


@router.post("", status_code=201, summary="E2 - Enregistrer une consultation (médecin)")
def creer(pid: str, b: ConsultationIn, user=Depends(require("medecin"))):
    if not col("patients").find_one({"_id": pid}, {"_id": 1}):
        raise HTTPException(404, "Patient inconnu")
    quand = b.date or utcnow()
    cons = {
        "id": new_id("C"),
        "date": quand,
        "motif": b.motif,
        "centre": user["centre"],
        "version": 1,
        "medecin": {"id": user["_id"], "nom": full_name(user)},
    }
    if b.pathologie:
        cons["pathologie"] = b.pathologie
    if b.notes:
        cons["notes"] = b.notes
    if b.constantes:
        cons["constantes"] = b.constantes
    if b.prescription:
        cons["prescription"] = [item.model_dump() for item in b.prescription]

    debut = datetime(quand.year, 1, 1, tzinfo=timezone.utc)
    c = col("consultations")
    res = c.update_one(
        {"patient": pid, "debut": debut, "nbConsultations": {"$lt": MAX_BUCKET}},
        {"$push": {"consultations": cons}, "$inc": {"nbConsultations": 1}},
    )
    if res.matched_count == 0:
        seq = c.count_documents({"patient": pid, "debut": debut}) + 1
        c.insert_one({
            "_id": f"CP-{pid}-{quand.year}-{seq}", "patient": pid, "debut": debut,
            "fin": datetime(quand.year, 12, 31, tzinfo=timezone.utc),
            "nbConsultations": 1, "consultations": [cons],
        })
    log_access(pid, user, "modification")
    return ser(cons)


@router.get("", summary="A2 - Consultations d'un patient sur une période")
def lister(pid: str, debut: Optional[date] = None, fin: Optional[date] = None,
           user=Depends(require("medecin", "infirmier"))):
    d = to_dt(debut) if debut else datetime(1900, 1, 1, tzinfo=timezone.utc)
    f = to_dt(fin).replace(hour=23, minute=59, second=59) if fin else datetime(2999, 1, 1, tzinfo=timezone.utc)
    paquets = col("consultations").find({"patient": pid, "debut": {"$lte": f}, "fin": {"$gte": d}})
    out = [x for p in paquets for x in p["consultations"] if d <= x["date"] <= f]
    out.sort(key=lambda x: x["date"], reverse=True)
    log_access(pid, user, "lecture")
    return ser(out)


@router.put("/{cid}", summary="E3 - Modifier avec contrôle de version + audit avant (médecin)")
def modifier(pid: str, cid: str, b: ConsultationUpdate, user=Depends(require("medecin"))):
    raw = b.model_dump(exclude={"version"}, exclude_none=True)
    if not raw:
        raise HTTPException(422, "Rien à modifier")

    # Récupérer l'état actuel avant modification pour l'audit (Règle 2)
    paquet = col("consultations").find_one(
        {"patient": pid, "consultations.id": cid},
        {"consultations.$": 1},
    )
    if not paquet or not paquet.get("consultations"):
        raise HTTPException(404, "Consultation inconnue")
    ancienne = paquet["consultations"][0]
    if ancienne.get("version") != b.version:
        raise HTTPException(409, "Version obsolète : la fiche a été modifiée entre-temps")

    avant = {
        "version": ancienne["version"],
        "notes": ancienne.get("notes"),
        "pathologie": ancienne.get("pathologie"),
    }

    res = col("consultations").update_one(
        {"patient": pid, "consultations": {"$elemMatch": {"id": cid, "version": b.version}}},
        {
            "$set": {f"consultations.$.{k}": v for k, v in raw.items()},
            "$inc": {"consultations.$.version": 1},
        },
    )
    if res.modified_count == 0:
        raise HTTPException(409, "Version obsolète : la fiche a été modifiée entre-temps")

    log_access(pid, user, "modification", avant=avant)
    return {"id": cid, "version": b.version + 1}
