"""E3 / E4 : état du jeu de répliques, lecture périmée, arrêt du primaire."""
import argparse, subprocess, threading, time
from pymongo import ReadPreference, WriteConcern
from pymongo.read_concern import ReadConcern
from common import client, DB


def container_name(host_short):
    return f"carnetsante-p02-{host_short}-1"


def status():
    c = client()
    rs = c.admin.command("replSetGetStatus")
    print(f"== Jeu de répliques {rs['set']} ==")
    for m in rs["members"]:
        print(f"{m['name']:<22} {m['stateStr']:<10} santé={m['health']}")
    print("\n== Volumes ==")
    for name, label in [
        ("patients", "patients"),
        ("consultations", "paquets de consultations"),
        ("centres", "centres"),
        ("vaccins", "vaccins"),
        ("personnel", "personnel"),
        ("rendezvous", "rendez-vous"),
        ("audits", "audits"),
    ]:
        print(f"{label:<26} {c[DB][name].estimated_document_count()}")


def stale(n=100):
    c = client()
    db = c[DB]
    db["stale_test"].drop()
    db.get_collection("stale_test", write_concern=WriteConcern("majority")).insert_one({"_id": "doc", "v": 0})
    counter = [0]

    def run(label, w, rc, causal):
        bad, lat = 0, []
        with c.start_session(causal_consistency=causal) as s:
            wr = db.get_collection("stale_test", write_concern=WriteConcern(w=w))
            rd = db.get_collection("stale_test", read_preference=ReadPreference.SECONDARY, read_concern=ReadConcern(rc))
            for _ in range(n):
                counter[0] += 1
                k = counter[0]
                wr.update_one({"_id": "doc"}, {"$set": {"v": k}}, session=s)
                t = time.perf_counter()
                doc = rd.find_one({"_id": "doc"}, session=s)
                lat.append((time.perf_counter() - t) * 1000)
                bad += (doc is None or doc["v"] != k)
        print(f"{label:<44} lectures périmées : {bad:>3}/{n}   latence lecture moy. : {sum(lat)/n:6.1f} ms")

    print("== Lecture sur secondaire juste après une écriture ==")
    run("A. w=1, readConcern local, sans session", 1, "local", False)
    run("B. w=majority, majority, session causale", "majority", "majority", True)


def wait_healthy(timeout=90):
    end = time.time() + timeout
    while time.time() < end:
        try:
            ms = client(serverSelectionTimeoutMS=2000).admin.command("replSetGetStatus")["members"]
            if len(ms) == 3 and all(m["stateStr"] in ("PRIMARY", "SECONDARY") for m in ms):
                return True
        except Exception:
            pass
        time.sleep(2)
    return False


def failover(w, secs=20):
    wc = "majority" if w == "majority" else int(w)
    admin = client()
    admin[DB]["panne_test"].drop()
    wr = client(retryWrites=False, serverSelectionTimeoutMS=500)[DB].get_collection(
        "panne_test", write_concern=WriteConcern(w=wc, wtimeout=3000)
    )
    stop, log, acked = threading.Event(), [], []

    def loop():
        i = 0
        while not stop.is_set():
            i += 1
            t = time.time()
            try:
                wr.insert_one({"_id": i})
                acked.append(i)
                log.append((t, True))
            except Exception:
                log.append((t, False))

    th = threading.Thread(target=loop)
    th.start()
    time.sleep(3)
    primary = admin.admin.command("hello")["primary"]
    cname = container_name(primary.split(":")[0])
    t_kill = time.time()
    subprocess.run(["docker", "kill", cname], check=True, capture_output=True)
    time.sleep(secs)
    stop.set()
    th.join()
    subprocess.run(["docker", "start", cname], check=True, capture_output=True)
    healthy = wait_healthy()
    found = {
        d["_id"]
        for d in client()[DB]
        .get_collection("panne_test", read_preference=ReadPreference.PRIMARY, read_concern=ReadConcern("majority"))
        .find({}, {"_id": 1})
    }
    lost = [i for i in acked if i not in found]

    fails = [t for t, ok in log if not ok and t >= t_kill]
    down = None
    if fails:
        before = [t for t, ok in log if ok and t < fails[0]]
        after = [t for t, ok in log if ok and t > fails[0]]
        if before and after:
            down = after[0] - before[-1]
    print(f"== Arrêt du primaire sous charge (w={w}) ==")
    print(f"primaire arrêté               : {primary} ({cname})")
    print(f"écritures tentées             : {len(log)} (acquittées {len(acked)}, échouées {len(log) - len(acked)})")
    print(f"indisponibilité en écriture   : {'%.1f s' % down if down is not None else 'non mesurée'}")
    print(f"acquittées puis PERDUES       : {len(lost)} {lost[:5] if lost else ''}")
    print(f"jeu de répliques reconstitué  : {'oui' if healthy else 'non'}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["status", "stale", "failover"])
    p.add_argument("--w", default="1", choices=["1", "majority"])
    a = p.parse_args()
    {"status": status, "stale": stale, "failover": lambda: failover(a.w)}[a.cmd]()
