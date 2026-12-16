# CarnetSante (projet P02)


# 1. Créer le fichier .env
cp .env.example .env    # puis changer les mots de passe

# 2. Démarrer toute l'infrastructure
docker compose up -d

# potentiellement pour les tests
set -a; source .env; set +a;
chmod +x scripts/demo.sh