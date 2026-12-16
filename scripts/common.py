import os
from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

URI = os.getenv("MONGO_URI")
if not URI:
    user = os.getenv("MONGO_APP_USER", "app")
    pwd = os.getenv("MONGO_APP_PASSWORD", "")
    db_name = os.getenv("MONGO_DB", "carnetsante")
    URI = f"mongodb://{user}:{pwd}@mongo1:27017,mongo2:27017,mongo3:27017/{db_name}?replicaSet=rs0&authSource=admin"

DB = os.getenv("MONGO_DB", "carnetsante")


def client(**kw):
    return MongoClient(URI, tz_aware=True, **kw)
