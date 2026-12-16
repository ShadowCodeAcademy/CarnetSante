"""Identification du personnel et contrôle des rôles (F4)."""
from fastapi import Depends, Header, HTTPException

from .db import col, full_name, utcnow


def current_user(x_user_id: str = Header(..., description="Identifiant du personnel connecté (champ _id de la collection personnel)")):
    u = col("personnel").find_one({"_id": x_user_id})
    if not u:
        raise HTTPException(401, "Utilisateur inconnu")
    return u


def require(*roles):
    """Dépendance FastAPI : n'autorise que les rôles listés (medecin, infirmier, accueil)."""
    def dep(u=Depends(current_user)):
        if u["role"] not in roles:
            raise HTTPException(403, f"Le rôle « {u['role']} » n'est pas autorisé pour cette action")
        return u
    return dep


def log_access(patient_id, user, action, avant=None):
    """Ajoute une ligne au journal d'audit (E6). Conserve 'avant' lors d'une modification."""
    doc = {
        "patient": patient_id,
        "date": utcnow(),
        "action": action,
        "utilisateur": {"id": user["_id"], "nom": full_name(user), "role": user["role"]},
    }
    if avant is not None:
        doc["avant"] = avant
    col("audits").insert_one(doc)
