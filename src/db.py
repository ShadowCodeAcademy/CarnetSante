"""Connexions MongoDB et Redis, et petits outils communs."""
import os
import uuid
from datetime import date, datetime, timezone

import redis
from bson import ObjectId
from pymongo import MongoClient, ReadPreference
from pymongo.write_concern import WriteConcern

# tz_aware : les dates lues dans MongoDB portent un fuseau (UTC), comme celles qu'on crée
mongo = MongoClient(os.environ["MONGO_URI"], tz_aware=True)
db = mongo[os.environ["MONGO_DB"]]
r = redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)

MAX_BUCKET = 50  # consultations par paquet (R8)

_READ = {
    "primary": ReadPreference.PRIMARY,
    "secondary": ReadPreference.SECONDARY,
    "secondaryPreferred": ReadPreference.SECONDARY_PREFERRED,
}


def col(name, w="majority", read="primary"):
    """Collection avec niveau d'écriture (w) et de lecture choisis.
    Sert aux expériences de cohérence : col("patients", w=1, read="secondary")."""
    wc = WriteConcern(w=int(w) if str(w).isdigit() else w)
    return db.get_collection(name, write_concern=wc, read_preference=_READ[read])


def utcnow():
    return datetime.now(timezone.utc)


def to_dt(d):
    """date -> datetime à minuit UTC (MongoDB stocke des datetime)."""
    if isinstance(d, datetime):
        return d
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


def new_id(prefix):
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def ser(x):
    """Rend un document JSON-compatible (ObjectId -> texte)."""
    if isinstance(x, ObjectId):
        return str(x)
    if isinstance(x, dict):
        return {k: ser(v) for k, v in x.items()}
    if isinstance(x, list):
        return [ser(v) for v in x]
    return x


def full_name(u):
    return f"{u.get('nom', '')} {u.get('prenom', '')}".strip()