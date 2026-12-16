"""E5 : mises à jour concurrentes (problème puis correction)."""
import os
import sys
import threading
import uuid
import httpx

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from common import client, DB

API = os.getenv("API_URL", "http://localhost:8000")
MED = {"X-User-Id": os.getenv("MEDECIN_ID", "PER-001")}
PID = os.getenv("TEST_PATIENT", "PAT-000001")


def _deux_soignants(action):
    barrier, res = threading.Barrier(2), []

    def go(txt):
        doc = action["read"]()
        barrier.wait()
        res.append(action["write"](doc, txt))

    ts = [threading.Thread(target=go, args=(t,)) for t in ("ajout-A", "ajout-B")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return res


def _scratch():
    coll = client()[DB]["concurrence_test"]
    coll.delete_many({})
    coll.insert_one({"_id": "c1", "notes": "initial", "version": 1})
    return coll


def test_probleme_mise_a_jour_perdue_sans_version():
    coll = _scratch()
    _deux_soignants({
        "read": lambda: coll.find_one({"_id": "c1"}),
        "write": lambda d, t: coll.update_one({"_id": "c1"}, {"$set": {"notes": d["notes"] + " | " + t}}),
    })
    final = coll.find_one({"_id": "c1"})["notes"]
    print("notes finales (sans version) :", final)
    assert not ("ajout-A" in final and "ajout-B" in final)


def test_correction_verrou_optimiste_mongo():
    coll = _scratch()
    res = _deux_soignants({
        "read": lambda: coll.find_one({"_id": "c1"}),
        "write": lambda d, t: coll.update_one(
            {"_id": "c1", "version": d["version"]},
            {"$set": {"notes": d["notes"] + " | " + t}, "$inc": {"version": 1}},
        ).matched_count,
    })
    assert sorted(res) == [0, 1]


def test_api_409_sur_version_obsolete():
    motif = "TEST-E5-" + uuid.uuid4().hex[:6]
    r = httpx.post(
        f"{API}/patients/{PID}/consultations",
        headers=MED,
        json={"motif": motif, "pathologie": "paludisme", "notes": "v1"},
    )
    assert r.status_code in (200, 201), r.text
    liste = lambda: httpx.get(f"{API}/patients/{PID}/consultations", headers=MED).json()
    c = next(x for x in liste() if x["motif"] == motif)
    codes = []
    barrier = threading.Barrier(2)

    def put(txt):
        barrier.wait()
        codes.append(
            httpx.put(
                f"{API}/patients/{PID}/consultations/{c['id']}",
                headers=MED,
                json={"version": c["version"], "notes": txt, "pathologie": "paludisme"},
            ).status_code
        )

    ts = [threading.Thread(target=put, args=(t,)) for t in ("médecin A", "médecin B")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    print("codes HTTP :", sorted(codes))
    assert sorted(codes) == [200, 409]
    assert next(x for x in liste() if x["id"] == c["id"])["version"] == c["version"] + 1
