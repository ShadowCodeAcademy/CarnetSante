"""E8 : explain() avant / après index (COLLSCAN -> IXSCAN)."""
from common import client, DB

CASES = [
    {
        "nom": "Q1 patients par nom (préfixe)",
        "coll": "patients",
        "filter": {"nom": {"$regex": "^HA"}},
        "index": [("nom", 1)],
    },
    {
        "nom": "Doublon patient par téléphone",
        "coll": "patients",
        "filter": {"telephone": "+237655000000"},
        "index": [("telephone", 1)],
    },
    {
        "nom": "Q2 consultations d'un patient",
        "coll": "consultations",
        "filter": {"patient": "PAT-000001"},
        "index": [("patient", 1), ("debut", 1)],
    },
    {
        "nom": "Q5 historique d'audit d'un patient",
        "coll": "audits",
        "filter": {"patient": "PAT-000001"},
        "index": [("patient", 1), ("date", -1)],
    },
]


def stages(x):
    out = []
    if isinstance(x, dict):
        if "stage" in x:
            out.append(x["stage"])
        for v in x.values():
            out += stages(v)
    elif isinstance(x, list):
        for v in x:
            out += stages(v)
    return out


def explain(db, case):
    cmd = {"explain": {"find": case["coll"], "filter": case["filter"]}, "verbosity": "executionStats"}
    for _ in range(2):  # 1er passage = chauffe du cache
        r = db.command(cmd)
    st = r["executionStats"]
    plan = "IXSCAN" if "IXSCAN" in stages(r["queryPlanner"]["winningPlan"]) else "COLLSCAN"
    return plan, st["totalDocsExamined"], st["totalKeysExamined"], st["nReturned"], st["executionTimeMillis"]


db = client()[DB]
print("| Requête | Moment | Plan | Docs examinés | Clés examinées | Retournés | ms |")
print("|---|---|---|---|---|---|---|")
for c in CASES:
    name = "_".join(f"{k}_{v}" for k, v in c["index"])
    try:
        db[c["coll"]].drop_index(name)
    except Exception:
        pass
    for moment in ("avant index", "après index"):
        if moment == "après index":
            db[c["coll"]].create_index(c["index"])
        print(f"| {c['nom']} | {moment} | " + " | ".join(map(str, explain(db, c))) + " |")

# Index complémentaires du modèle physique
db["patients"].create_index([("vaccinations.vaccin.maladie", 1)])
db["patients"].create_index([("aire", 1)])
db["patients"].create_index([("centre", 1)])
db["rendezvous"].create_index([("centre", 1), ("date", 1), ("statut", 1)])
