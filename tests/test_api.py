"""Tests fonctionnels automatisés de l'API CarnetSanté (E10, F1-F5)."""
import os
import sys
import time
import uuid
import pytest
import httpx
from pymongo.errors import WriteError

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from common import client, DB

API = os.getenv("API_URL", "http://localhost:8000")
MED = {"X-User-Id": "PER-001"}   # medecin (CTR-01)
INF = {"X-User-Id": "PER-002"}   # infirmier (CTR-01)
ACC = {"X-User-Id": "PER-003"}   # accueil (CTR-01)


def test_01_validation_json_schema():
    """F5 : MongoDB rejette un document invalide (sexe non autorisé)."""
    db = client()[DB]
    with pytest.raises(WriteError) as exc:
        db["patients"].insert_one({"nom": "TEST", "prenom": "Invalide", "sexe": "X"})
    print(f"\n  [F5] Rejet MongoDB confirmé (code {exc.value.code}) : sexe='X' refusé par $jsonSchema")


def test_02_roles_et_confidentialite():
    """F4 & A1 : Seul l'accueil crée un dossier ; l'accueil ne voit pas le médical."""
    payload = {
        "nom": "TESTAUTO",
        "prenom": "Amina",
        "sexe": "F",
        "dateNaissance": "1998-03-15",
        "groupeSanguin": "O+",
        "telephone": f"+23769{uuid.uuid4().int % 10000000:07d}",
        "antecedents": ["asthme"],
        "allergies": ["penicilline"],
        "centre": "CTR-01",
    }
    r_interdit = httpx.post(f"{API}/patients", headers=MED, json=payload)
    assert r_interdit.status_code == 403

    r_ok = httpx.post(f"{API}/patients", headers=ACC, json=payload)
    assert r_ok.status_code == 201
    pid = r_ok.json()["_id"]

    lecture_acc = httpx.get(f"{API}/patients/{pid}", headers=ACC).json()
    assert "antecedents" not in lecture_acc
    assert "vaccinations" not in lecture_acc

    lecture_med = httpx.get(f"{API}/patients/{pid}", headers=MED).json()
    assert lecture_med["antecedents"] == ["asthme"]
    assert "vaccinsAFaire" in lecture_med

    print(f"\n  [F4/A1] Patient {pid} créé par Accueil (Médecin bloqué HTTP {r_interdit.status_code})")
    print(f"          Champs vus par Accueil : {list(lecture_acc.keys())}")
    print(f"          Données médicales vues par Médecin : antecedents={lecture_med['antecedents']}, vaccinsAFaire={lecture_med['vaccinsAFaire']}")


def test_03_vaccination_par_dose_sans_doublon():
    """E4 : Le couple (vaccin, dose) est unique, mais une nouvelle dose est acceptée."""
    pid = "PAT-000001"
    client()[DB]["patients"].update_one({"_id": pid}, {"$pull": {"vaccinations": {"vaccin.id": "VAC-BCG"}}})

    r1 = httpx.post(f"{API}/patients/{pid}/vaccinations", headers=INF,
                    json={"vaccin": "VAC-BCG", "dose": 1, "lot": "L-TEST-1"})
    assert r1.status_code == 201

    r1_dup = httpx.post(f"{API}/patients/{pid}/vaccinations", headers=INF,
                        json={"vaccin": "VAC-BCG", "dose": 1, "lot": "L-TEST-1"})
    assert r1_dup.status_code == 409

    r2 = httpx.post(f"{API}/patients/{pid}/vaccinations", headers=INF,
                    json={"vaccin": "VAC-BCG", "dose": 2, "lot": "L-TEST-2"})
    assert r2.status_code == 201

    print(f"\n  [E4] Patient {pid} : Dose 1 -> HTTP {r1.status_code} | Doublon Dose 1 -> HTTP {r1_dup.status_code} | Dose 2 -> HTTP {r2.status_code}")


def test_04_file_redis_priorisee_et_prise_en_charge():
    """F3, A4 & E5 : Un patient urgent passe avant un patient normal dans Redis."""
    r_norm = httpx.post(f"{API}/rendezvous", headers=ACC,
                        json={"patientId": "PAT-000002", "motif": "Contrôle", "priorite": "normale"})
    r_urg = httpx.post(f"{API}/rendezvous", headers=ACC,
                       json={"patientId": "PAT-000003", "motif": "Forte fièvre", "priorite": "urgent"})
    assert r_norm.status_code == 201 and r_urg.status_code == 201

    id_urg = r_urg.json()["_id"]
    id_norm = r_norm.json()["_id"]
    file_res = httpx.get(f"{API}/centres/CTR-01/file", headers=MED).json()
    assert file_res["source"] == "redis"
    ids_file = [item["id"] for item in file_res["items"]]
    assert ids_file.index(id_urg) < ids_file.index(id_norm)

    pec = httpx.post(f"{API}/rendezvous/{id_urg}/prise-en-charge", headers=INF)
    assert pec.status_code == 200
    assert pec.json()["statut"] == "en_cours"
    assert "attenteMinutes" in pec.json()

    print(f"\n  [F3/A4] File Redis (source={file_res['source']}) : Urgent ({id_urg}) classé en pos #{ids_file.index(id_urg)+1} avant Normal ({id_norm}) en pos #{ids_file.index(id_norm)+1}")
    print(f"          Prise en charge {id_urg} : statut='{pec.json()['statut']}', attenteMinutes={pec.json()['attenteMinutes']}")


def test_05_audit_et_analytique():
    """A5 & E6 : L'historique d'audit et les statistiques répondent 200 avec données."""
    audits = httpx.get(f"{API}/patients/PAT-000001/audit", headers=MED)
    assert audits.status_code == 200
    assert len(audits.json()) > 0
    print(f"\n  [A5] Audit PAT-000001 : {len(audits.json())} entrées trouvées (dernière : {audits.json()[0]})")

    for endpoint in [
        "/stats/pathologies-par-mois",
        "/stats/couverture-vaccinale?maladie=polio",
        "/stats/attente-par-centre",
        "/stats/acces-par-utilisateur",
        "/stats/consultations-par-centre",
    ]:
        t0 = time.time()
        res = httpx.get(f"{API}{endpoint}", headers=MED, timeout=None)
        duree = time.time() - t0
        assert res.status_code == 200, f"Échec sur {endpoint}: {res.text}"
        data = res.json()
        apercu = data[:2] if isinstance(data, list) else data
        print(f"  [E6] {endpoint} ({duree:.2f}s) -> {apercu}")
