#!/bin/sh
# Initialise le jeu de répliques rs0 (3 nœuds) et crée l'utilisateur de l'application.
set -e
AUTH="-u $MONGO_ROOT_USER -p $MONGO_ROOT_PASSWORD --authenticationDatabase admin"

mongosh --host mongo1 --quiet $AUTH --eval '
try { rs.status(); print("jeu de repliques deja initialise"); }
catch (e) {
  rs.initiate({ _id: "rs0", members: [
    { _id: 0, host: "mongo1:27017", priority: 2 },
    { _id: 1, host: "mongo2:27017" },
    { _id: 2, host: "mongo3:27017" } ] });
  print("jeu de repliques initialise");
}'

# attendre que mongo1 soit primaire
until mongosh --host mongo1 --quiet $AUTH --eval 'quit(db.hello().isWritablePrimary ? 0 : 1)'; do
  echo "attente du primaire..."; sleep 2
done

mongosh --host mongo1 --quiet $AUTH --eval "
const a = db.getSiblingDB('admin');
if (!a.getUser('$MONGO_APP_USER')) {
  a.createUser({ user: '$MONGO_APP_USER', pwd: '$MONGO_APP_PASSWORD',
                 roles: [ { role: 'readWrite', db: '$MONGO_DB' } ] });
  print('utilisateur applicatif cree');
}"
echo "init termine"
