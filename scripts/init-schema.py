import os
from pymongo import MongoClient

client = MongoClient(os.environ["MONGO_URI"])
db = client[os.environ["MONGO_DB"]]

PATHOLOGIES_ENUM = [
    "paludisme", "bronchite", "gastro_enterite",
    "hypertension", "angine", "dermatose", "typhoide",
]

SCHEMAS = {
    "aires": {
        "bsonType": "object",
        "required": ["nom"],
        "properties": {"nom": {"bsonType": "string"}},
    },
    "centres": {
        "bsonType": "object",
        "required": ["nom", "localite", "aire"],
        "properties": {
            "nom": {"bsonType": "string"},
            "localite": {"bsonType": "string"},
            "aire": {"bsonType": "string"},
        },
    },
    "personnel": {
        "bsonType": "object",
        "required": ["nom", "prenom", "login", "role", "centre"],
        "properties": {
            "nom": {"bsonType": "string"},
            "prenom": {"bsonType": "string"},
            "login": {"bsonType": "string"},
            "role": {"enum": ["medecin", "infirmier", "accueil"]},
            "centre": {"bsonType": "string"},
        },
    },
    "vaccins": {
        "bsonType": "object",
        "required": ["nom", "maladieCible"],
        "properties": {
            "nom": {"bsonType": "string"},
            "maladieCible": {"bsonType": "string"},
        },
    },
    "patients": {
        "bsonType": "object",
        "required": ["nom", "prenom", "dateNaissance", "sexe", "creePar", "centre", "aire"],
        "properties": {
            "nom": {"bsonType": "string"},
            "prenom": {"bsonType": "string"},
            "sexe": {"enum": ["M", "F"]},
            "groupeSanguin": {"enum": ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]},
            "telephone": {"bsonType": "string"},
            "adresse": {"bsonType": "string"},
            "contactUrgence": {
                "bsonType": "object",
                "required": ["nom", "telephone"],
                "properties": {
                    "nom": {"bsonType": "string"},
                    "telephone": {"bsonType": "string"},
                },
            },
            "antecedents": {"bsonType": "array"},
            "allergies": {"bsonType": "array"},
            "vaccinations": {
                "bsonType": "array",
                "maxItems": 50,
                "items": {
                    "bsonType": "object",
                    "required": ["vaccin", "dose", "centre", "date", "lot", "infirmier"],
                    "properties": {
                        "dose": {"bsonType": "int", "minimum": 1},
                        "centre": {"bsonType": "string"},
                    },
                },
            },
        },
    },
    "consultations": {
        "bsonType": "object",
        "required": ["patient", "debut", "fin", "nbConsultations", "consultations"],
        "properties": {
            "patient": {"bsonType": "string"},
            "nbConsultations": {"bsonType": "int", "minimum": 0, "maximum": 50},
            "consultations": {
                "bsonType": "array",
                "maxItems": 50,
                "items": {
                    "bsonType": "object",
                    "required": ["id", "date", "motif", "centre", "version", "medecin"],
                    "properties": {
                        "centre": {"bsonType": "string"},
                        "pathologie": {"enum": PATHOLOGIES_ENUM},
                        "constantes": {"bsonType": "object"},
                        "prescription": {
                            "bsonType": "array",
                            "items": {
                                "bsonType": "object",
                                "required": ["medicament", "posologie", "duree"],
                                "properties": {
                                    "medicament": {"bsonType": "string"},
                                    "posologie": {"bsonType": "string"},
                                    "duree": {"bsonType": "string"},
                                },
                            },
                        },
                    },
                },
            },
        },
    },
    "rendezvous": {
        "bsonType": "object",
        "required": ["patient", "centre", "date", "statut", "heureArrivee", "motif", "priorite"],
        "properties": {
            "centre": {"bsonType": "string"},
            "statut": {"enum": ["en_attente", "en_cours", "termine", "annule"]},
            "motif": {"bsonType": "string"},
            "priorite": {"enum": ["normale", "urgent"]},
        },
    },
    "audits": {
        "bsonType": "object",
        "required": ["patient", "date", "action", "utilisateur"],
        "properties": {
            "patient": {"bsonType": "string"},
            "action": {"enum": ["creation", "lecture", "modification"]},
            "avant": {
                "bsonType": "object",
                "properties": {
                    "version": {"bsonType": "int"},
                    "notes": {"bsonType": ["string", "null"]},
                    "pathologie": {"bsonType": ["string", "null"]},
                },
            },
        },
    },
}

existantes = set(db.list_collection_names())

for nom, schema in SCHEMAS.items():
    if nom not in existantes:
        db.create_collection(nom, validator={"$jsonSchema": schema})
        print(f"+ Collection créée : {nom}")
    else:
        db.command({"collMod": nom, "validator": {"$jsonSchema": schema}})
        print(f"~ Validateur mis à jour : {nom}")

print("Schéma enrichi initialisé avec succès (sans index pour les mesures E8).")