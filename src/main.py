from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import WriteError

from .db import col, mongo, r, ser
from .routes import consultations, patients, rendezvous, stats

app = FastAPI(title="CarnetSanté API", description="Projet P02 - IFT533. Identification : en-tête X-User-Id (champ _id du personnel).")

# Flutter web tourne sur un autre port : on autorise les appels (développement)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for module in (patients, consultations, rendezvous, stats):
    app.include_router(module.router)


@app.exception_handler(WriteError)
async def refus_validateur(request: Request, exc: WriteError):
    """Document refusé par le validateur $jsonSchema de MongoDB."""
    return JSONResponse(status_code=422, content={"detail": "Document refusé par le validateur", "erreur": str(exc)})


@app.get("/health", tags=["technique"])
def health():
    hello = mongo.admin.command("hello")
    return {"mongo_primaire": hello.get("primary"), "mongo_membres": hello.get("hosts"), "redis": r.ping()}


@app.get("/centres", tags=["référentiels"])
def centres():
    return ser(list(col("centres").find()))


@app.get("/vaccins", tags=["référentiels"])
def vaccins():
    return ser(list(col("vaccins").find()))


@app.get("/personnel", tags=["référentiels"], summary="Liste du personnel (pour choisir l'utilisateur connecté)")
def personnel():
    return ser(list(col("personnel").find({}, {"nom": 1, "prenom": 1, "role": 1, "centre": 1})))