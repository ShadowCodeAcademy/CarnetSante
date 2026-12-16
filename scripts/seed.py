import os
import random
import time
from datetime import datetime, timedelta, timezone
from faker import Faker
from pymongo import MongoClient
import redis

SEED = 42
random.seed(SEED)
fake = Faker("fr_FR")
Faker.seed(SEED)

mongo = MongoClient(os.environ["MONGO_URI"], tz_aware=True)
db = mongo[os.environ["MONGO_DB"]]
r = redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)

t0 = time.time()
print("1. Suppression complète des données, index secondaires et cache Redis...")
for col in ["aires", "centres", "personnel", "vaccins", "patients", "consultations", "rendezvous", "audits"]:
    db[col].delete_many({})
    db[col].drop_indexes()  # garantit l'absence d'index avant la mesure COLLSCAN (E8)
r.flushdb()

# 1. Une seule Aire de santé et 12 Centres rattachés à cette même aire
aires = [
    {"_id": "AIR-NGD", "nom": "Aire de santé de Ngaoundéré"},
]
db.aires.insert_many(aires)

centres = []
for i in range(1, 13):
    centres.append({
        "_id": f"CTR-{i:02d}",
        "nom": f"Centre de Santé Intégré {i}",
        "localite": "Ngaoundéré",
        "aire": "AIR-NGD",
    })
db.centres.insert_many(centres)

# 2. Personnel (36 : 1 médecin, 1 infirmier, 1 agent d'accueil par centre)
personnel = []
medecins, infirmiers, accueils = [], [], []
idx_p = 1
for c in centres:
    for role in ["medecin", "infirmier", "accueil"]:
        p = {
            "_id": f"PER-{idx_p:03d}",
            "nom": fake.last_name().upper(),
            "prenom": fake.first_name(),
            "login": f"user{idx_p:03d}",
            "role": role,
            "centre": c["_id"],
        }
        personnel.append(p)
        if role == "medecin":
            medecins.append(p)
        elif role == "infirmier":
            infirmiers.append(p)
        else:
            accueils.append(p)
        idx_p += 1
db.personnel.insert_many(personnel)

# 3. Vaccins (6)
vaccins = [
    {"_id": "VAC-BCG", "nom": "BCG", "maladieCible": "tuberculose"},
    {"_id": "VAC-POLIO", "nom": "VPO", "maladieCible": "polio"},
    {"_id": "VAC-TETANOS", "nom": "VAT", "maladieCible": "tetanos"},
    {"_id": "VAC-ROUGEOLE", "nom": "VAR", "maladieCible": "rougeole"},
    {"_id": "VAC-FJAUNE", "nom": "VAA", "maladieCible": "fievre_jaune"},
    {"_id": "VAC-HEPB", "nom": "VHB", "maladieCible": "hepatite_b"},
]
db.vaccins.insert_many(vaccins)

# 4. Patients (50 000 avec nouveaux champs et vaccinations avec dose + centre)
print("2. Génération de 50 000 patients...")
ANTECEDENTS_POOL = ["asthme", "hypertension", "diabete", "drepanocytose", "ulcere"]
ALLERGIES_POOL = ["penicilline", "aspirine", "arachides", "sulfamides", "iode"]
GROUPES_SANGUINS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
QUARTIERS = ["Bini", "Dang", "Sabongari", "Baladji", "Mbidjoro", "Burkina", "Norvégien"]

patients_batch = []
patients_meta = []

for i in range(1, 50_001):
    pid = f"PAT-{i:06d}"
    nom = fake.last_name().upper()
    prenom = fake.first_name()
    centre = random.choice(centres)
    agent = random.choice(accueils)

    nb_vac = random.randint(0, 4)
    vac_choisis = random.sample(vaccins, nb_vac)
    vaccinations_doc = []
    for v in vac_choisis:
        inf = random.choice(infirmiers)
        vaccinations_doc.append({
            "vaccin": {"id": v["_id"], "nom": v["nom"], "maladie": v["maladieCible"]},
            "dose": random.choice([1, 2]),
            "centre": inf["centre"],
            "date": datetime(random.randint(2020, 2026), random.randint(1, 12), random.randint(1, 28), tzinfo=timezone.utc),
            "lot": f"L-{random.randint(20, 26)}-{random.randint(1, 999):03d}",
            "infirmier": {"id": inf["_id"], "nom": f"{inf['nom']} {inf['prenom']}"},
        })

    doc = {
        "_id": pid,
        "nom": nom,
        "prenom": prenom,
        "sexe": random.choice(["M", "F"]),
        "groupeSanguin": random.choice(GROUPES_SANGUINS),
        "telephone": f"+2376{random.randint(50000000, 99999999)}",
        "adresse": f"Quartier {random.choice(QUARTIERS)}, Ngaoundéré",
        "contactUrgence": {
            "nom": f"{fake.last_name().upper()} {fake.first_name()}",
            "telephone": f"+2376{random.randint(50000000, 99999999)}",
        },
        "dateNaissance": datetime(random.randint(1950, 2025), random.randint(1, 12), random.randint(1, 28), tzinfo=timezone.utc),
        "dateCreation": datetime(2025, random.randint(1, 12), random.randint(1, 28), tzinfo=timezone.utc),
        "antecedents": random.sample(ANTECEDENTS_POOL, random.randint(0, 2)),
        "allergies": random.sample(ALLERGIES_POOL, random.randint(0, 1)),
        "creePar": agent["_id"],
        "centre": centre["_id"],
        "aire": "AIR-NGD",
        "vaccinations": vaccinations_doc,
    }
    patients_batch.append(doc)
    patients_meta.append((pid, f"{nom} {prenom}", centre["_id"]))

    if len(patients_batch) == 5000:
        db.patients.insert_many(patients_batch, ordered=False)
        patients_batch.clear()

# 5. Consultations (500 000 en paquets avec centre, constantes et prescription)
print("3. Génération de 500 000 consultations en paquets (bucket)...")
PATHOLOGIES = ["paludisme", "bronchite", "gastro_enterite", "hypertension", "angine", "dermatose", "typhoide"]
MOTIFS = ["fièvre", "toux", "douleurs abdominales", "céphalées", "fatigue", "contrôle"]
MEDICAMENTS = [
    ("Artéméther-Luméfantrine", "1 comprimé matin et soir", "3 jours"),
    ("Paracétamol 1g", "1 comprimé 3 fois par jour", "5 jours"),
    ("Amoxicilline 500mg", "2 gélules matin et soir", "7 jours"),
    ("Sels de réhydratation orale", "1 sachet après chaque selle", "3 jours"),
]

paquets_batch = []
cid_counter = 1

for pid, _, centre_origine in patients_meta:
    for annee in (2025, 2026):
        liste_c = []
        for _ in range(5):
            # 80 % dans le centre d'origine, 20 % dans un autre centre (pour l'analyse dossier partagé)
            med = random.choice(medecins) if random.random() < 0.2 else next(m for m in medecins if m["centre"] == centre_origine)
            medoc, poso, duree = random.choice(MEDICAMENTS)
            c_doc = {
                "id": f"C-{cid_counter:07d}",
                "date": datetime(annee, random.randint(1, 12), random.randint(1, 28), random.randint(8, 17), 0, tzinfo=timezone.utc),
                "motif": random.choice(MOTIFS),
                "centre": med["centre"],
                "pathologie": random.choice(PATHOLOGIES),
                "notes": "Examen clinique effectué",
                "constantes": {
                    "temperature": round(random.uniform(36.5, 39.8), 1),
                    "tension": f"{random.randint(10, 15)}/{random.randint(6, 9)}",
                    "poidsKg": random.randint(12, 95),
                },
                "prescription": [{"medicament": medoc, "posologie": poso, "duree": duree}],
                "version": 1,
                "medecin": {"id": med["_id"], "nom": f"{med['nom']} {med['prenom']}"},
            }
            liste_c.append(c_doc)
            cid_counter += 1

        paquets_batch.append({
            "_id": f"CP-{pid}-{annee}-1",
            "patient": pid,
            "debut": datetime(annee, 1, 1, tzinfo=timezone.utc),
            "fin": datetime(annee, 12, 31, 23, 59, 59, tzinfo=timezone.utc),
            "nbConsultations": len(liste_c),
            "consultations": liste_c,
        })

    if len(paquets_batch) >= 5000:
        db.consultations.insert_many(paquets_batch, ordered=False)
        paquets_batch.clear()

if paquets_batch:
    db.consultations.insert_many(paquets_batch, ordered=False)

# 6. Rendez-vous (2 000 dont 60 aujourd'hui dans Redis avec priorité et motif)
print("4. Génération des rendez-vous et de la file Redis priorisée...")
aujourdhui = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
jour_str = aujourdhui.strftime("%Y-%m-%d")
rdv_batch = []

for i in range(1, 2001):
    pid, pnom, cid = random.choice(patients_meta)
    est_aujourdhui = i <= 60
    date_rdv = aujourdhui if est_aujourdhui else aujourdhui - timedelta(days=random.randint(1, 30))
    arrivee = date_rdv + timedelta(hours=random.randint(7, 15), minutes=random.randint(0, 59))
    statut = "en_attente" if est_aujourdhui else "termine"
    motif = random.choice(MOTIFS)
    priorite = "urgent" if random.random() < 0.25 else "normale"
    rdv_id = f"RDV-{date_rdv.strftime('%Y%m%d')}-{i:04d}"

    doc_rdv = {
        "_id": rdv_id,
        "patient": {"id": pid, "nom": pnom},
        "centre": cid,
        "date": date_rdv,
        "statut": statut,
        "motif": motif,
        "priorite": priorite,
        "heureArrivee": arrivee,
    }
    if statut == "termine":
        attente = random.randint(5, 65)
        doc_rdv["heureService"] = arrivee + timedelta(minutes=attente)
        doc_rdv["attenteMinutes"] = attente
    else:
        # Score Redis : (0 si urgent, 1 sinon) * 10^13 + horodatage ms
        prefixe = 0 if priorite == "urgent" else 1
        score = prefixe * (10**13) + int(arrivee.timestamp() * 1000)
        r.zadd(f"file:{cid}:{jour_str}", {rdv_id: score})
        r.hset(f"rdv:{rdv_id}", mapping={"patient": pid, "nom": pnom, "motif": motif, "priorite": priorite})
        r.expire(f"file:{cid}:{jour_str}", 172800)
        r.expire(f"rdv:{rdv_id}", 172800)

    rdv_batch.append(doc_rdv)

db.rendezvous.insert_many(rdv_batch, ordered=False)

# 7. Audits (10 000 entrées)
print("5. Génération de 10 000 entrées d'audit...")
audits_batch = []
for i in range(10_000):
    pid, _, _ = random.choice(patients_meta)
    user = random.choice(personnel)
    audits_batch.append({
        "patient": pid,
        "date": aujourdhui - timedelta(minutes=random.randint(1, 40000)),
        "action": random.choice(["creation", "lecture", "modification"]),
        "utilisateur": {"id": user["_id"], "nom": f"{user['nom']} {user['prenom']}", "role": user["role"]},
    })
db.audits.insert_many(audits_batch, ordered=False)
duree = round(time.time() - t0, 2)
print(f"\nChargement terminé en {duree}s :")
print(f" - Aires         : {db.aires.count_documents({})}")
print(f" - Centres       : {db.centres.count_documents({})}")
print(f" - Patients      : {db.patients.count_documents({})}")
print(f" - Paquets cons. : {db.consultations.count_documents({})} (500 000 consultations)")
print(f" - Rendez-vous   : {db.rendezvous.count_documents({})}")
print(f" - Audits        : {db.audits.count_documents({})}")