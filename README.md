# CarnetSante

## Contexte
Un district sanitaire fictif de l’Adamaoua remplace les carnets papier par un dossier patient numérique partagé entre ses centres de santé. Toutes les données sont fictives.

## Fonctionnalités
- F1 Dossier patient : identité, antécédents, allergies, vaccinations.
- F2 Consultations rangées par paquets (motif bucket) pour éviter qu’un document ne grossisse sans limite.
- F3 Rendez-vous et file d’attente du jour par centre dans Redis.
- F4 Rôles (médecin, infirmier, accueil) et journal d’audit des consultations du dossier.
- F5 Validation du schéma par $jsonSchema.

## Requêtes minimales 
- Q1 dossier complet d’un patient ;
- Q2 consultations d’un patient sur une période ;
- Q3 patients non vaccinés contre une maladie donnée ;
- Q4 file d’attente d’un centre ; Q5 historique d’accès à un dossier.

## Distribution et cohérence 
- Jeu de répliques à 3 nœuds ;
- Lectures sur un secondaire (readPreference) :
- Montrer une lecture périmée juste après une écriture, puis la corriger par sessions causales ou readConcern.

## Concurrence 
Deux soignants modifient la même fiche : verrouillage optimiste par champ de version.

## Analytique 
Consultations par pathologie et par mois, couverture vaccinale par aire de santé, temps d’attente moyen par centre.

## Volume 
- 50 000 patients,
- 500 000 consultations,
- 12 centres.
