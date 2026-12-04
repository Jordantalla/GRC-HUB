-- ---------------------------------------------------------------------------
-- Comptes Oracle du poste de DÉVELOPPEMENT (Oracle XE 21c ou plus récent).
--
-- À exécuter UNE fois dans SQL Developer, connecté avec le compte SYSTEM, puis
-- « Exécuter le script » (F5). SQL Developer demande les deux mots de passe :
-- reprenez ceux du fichier .env (ORACLE_DATABASE_URL et TEST_DATABASE_URL).
-- Le guide docs/apprentissage/19-oracle.md explique chaque ligne.
--
-- Deux comptes, selon le principe du moindre privilège :
--   GRC_APP        : propriétaire des tables de l'application. Ne peut créer que
--                    ses propres objets (tables, séquences, déclencheurs, vues).
--   GRC_TEST_ADMIN : sert UNIQUEMENT au lanceur de tests de Django, qui crée un
--                    utilisateur et un espace de stockage temporaires, puis les
--                    supprime. Il a donc besoin de droits d'administration : il
--                    ne doit jamais être utilisé par l'application.
-- ---------------------------------------------------------------------------

-- N'affiche pas les mots de passe dans la sortie du script.
SET VERIFY OFF

-- Les comptes sont créés dans la base « enfichable » XEPDB1, pas à la racine.
ALTER SESSION SET CONTAINER = XEPDB1;

CREATE USER grc_app IDENTIFIED BY "&&mot_de_passe_grc_app"
    DEFAULT TABLESPACE users
    QUOTA 1G ON users;

GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE TRIGGER, CREATE VIEW
    TO grc_app;

CREATE USER grc_test_admin IDENTIFIED BY "&&mot_de_passe_grc_test_admin";

GRANT CREATE USER, ALTER USER, DROP USER, CREATE TABLESPACE, DROP TABLESPACE
    TO grc_test_admin;

-- WITH ADMIN OPTION : grc_test_admin peut transmettre ces droits à l'utilisateur
-- de test qu'il crée (et seulement ces droits-là).
GRANT CREATE SESSION, CREATE TABLE, CREATE SEQUENCE, CREATE PROCEDURE, CREATE TRIGGER
    TO grc_test_admin WITH ADMIN OPTION;

UNDEFINE mot_de_passe_grc_app
UNDEFINE mot_de_passe_grc_test_admin
