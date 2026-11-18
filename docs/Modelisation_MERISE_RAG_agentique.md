# Dossier de modélisation MERISE — Système RAG agentique *Enterprise*

> Plateforme documentaire intelligente avec ingestion PDF et agent ReAct.
> Du cadrage conceptuel à la structure physique de la base de données.

| Élément | Valeur |
|---|---|
| **Périmètre** | Enterprise multi-organisations, départements et espaces documentaires |
| **Approche** | MERISE : données, traitements, organisation et implémentation |
| **Stack cible** | React · FastAPI · **Supabase (Auth + Postgres/RLS + Storage)** · Qdrant · Celery/Redis · LangGraph · BGE-M3 · **ELK** |
| **Version** | 1.1 — *màj : ELK pour l'observabilité, Supabase Auth/RLS pour l'identité et les droits* |

**Conventions**
- Identifiants techniques = **UUID**.
- Les **vecteurs** restent dans **Qdrant** ; **PostgreSQL** conserve les entités métier, métadonnées et la référence au point Qdrant.
- `DOCUMENT` et `VERSION_DOCUMENT` sont séparés → réindexation, historique et chunks jamais mélangés entre versions.
- **Identité & droits (v1.1)** : **Supabase Auth** gère l'authentification (JWT) ; les rôles/adhésions vivent dans **PostgreSQL (Supabase)** avec **RLS** comme 2ᵉ verrou. La **décision d'autorisation reste côté FastAPI** — le RLS ne protège pas Qdrant, dont les filtres tenant sont calculés côté serveur.
- **Observabilité (v1.1)** : instrumentation **OpenTelemetry** exportée vers **ELK** (Elasticsearch + Kibana).

---

## Sommaire

1. [Règles de gestion](#1-règles-de-gestion)
2. [Dictionnaire des données](#2-dictionnaire-des-données)
3. [MCD — Modèle conceptuel des données](#3-mcd--modèle-conceptuel-des-données)
4. [MLD — Modèle logique des données](#4-mld--modèle-logique-des-données)
5. [MPD — Modèle physique (PostgreSQL + Qdrant)](#5-mpd--modèle-physique)
6. [MCT — Modèle conceptuel des traitements](#6-mct--modèle-conceptuel-des-traitements)
7. [MOT — Modèle organisationnel des traitements](#7-mot--modèle-organisationnel-des-traitements)
8. [MOD — Données et responsabilités](#8-mod--données-et-responsabilités)
9. [Flux et échanges](#9-flux-et-échanges)
10. [Contrôles, contraintes et sécurité](#10-contrôles-contraintes-et-sécurité)
11. [Correspondance avec l'architecture technique](#11-correspondance-avec-larchitecture-technique)
12. [Points à arbitrer & ordre de validation](#12-points-à-arbitrer--ordre-de-validation)

---

## 1. Règles de gestion

| Code | Règle |
|---|---|
| RG-01 | Chaque organisation possède un identifiant unique. |
| RG-02 | Un département appartient à une seule organisation. |
| RG-03 | Un espace appartient à une organisation et, facultativement, à un département de cette organisation. |
| RG-04 | Un utilisateur peut être membre de plusieurs organisations ; adhésion **unique** par couple utilisateur/organisation. |
| RG-05 | Le rôle d'organisation est porté par l'**adhésion**, pas par l'utilisateur global. |
| RG-06 | Un accès espace n'est accordé qu'à un utilisateur **déjà membre** de l'organisation propriétaire. |
| RG-07 | Un document appartient à un seul espace ; le nom de fichier n'est pas une clé. |
| RG-08 | Une version est numérotée de façon **unique** dans un document. |
| RG-09 | Un job d'ingestion porte sur une version précise (statut, dates, compteur de tentatives). |
| RG-10 | Un chunk appartient à une seule version et conserve index, texte et provenance page/section. |
| RG-11 | Un point Qdrant a un UUID unique et référence un chunk relationnel. |
| RG-12 | Une conversation est liée à un utilisateur **et** à un espace auquel il a accès. |
| RG-13 | Un message appartient à une conversation et a un rôle (`system`/`user`/`assistant`/`tool`). |
| RG-14 | Une exécution agentique appartient à une conversation et peut référencer le message déclencheur. |
| RG-15 | Un appel d'outil appartient à une exécution ; un appel retriever peut produire plusieurs résultats. |
| RG-16 | Toute recherche est filtrée **côté serveur** selon l'organisation et l'espace autorisés. |
| RG-17 | Supprimer une version ⇒ supprimer/invalider ses chunks **et** points vectoriels. |
| RG-18 | Un document n'est interrogeable que si sa version courante est indexée et dans un état autorisé. |

---

## 2. Dictionnaire des données

| Terme | Définition |
|---|---|
| Organisation | Entité cliente ou unité administrative principale du système. |
| Département | Subdivision organisationnelle d'une organisation. |
| Espace documentaire | Périmètre de classement, d'accès et de recherche de documents. |
| Adhésion | Lien utilisateur ↔ organisation, porteur d'un rôle organisationnel. |
| Accès espace | Autorisation explicite d'un utilisateur à un espace documentaire. |
| Document | Identité logique d'un PDF, indépendante de ses versions. |
| Version document | Fichier physique déterminé par son checksum et son numéro de version. |
| Job ingestion | Exécution du pipeline sur une version précise. |
| Page document | Unité de provenance de l'extraction (une page PDF). |
| Chunk | Segment de texte indexable, rattaché à une version et à sa provenance. |
| Point vectoriel | Vecteur + payload conservés dans Qdrant, identifié par un UUID. |
| Conversation | Fil d'échange d'un utilisateur dans un espace documentaire. |
| Message | Question, réponse ou contenu technique d'une conversation. |
| Exécution agent | Traitement d'une question par l'orchestrateur agentique. |
| Appel outil | Invocation d'un outil par l'agent (ex. le retriever). |
| Résultat recherche | Passage retourné par le retriever avec score et rang. |

---

## 3. MCD — Modèle conceptuel des données

Objets métier et associations, indépendamment de PostgreSQL/Qdrant. Les associations **porteuses d'attributs** (`ADHESION_ORG`, `ACCES_ESPACE`, `CHUNK_PAGE`) deviendront des tables associatives dans le MLD.

```mermaid
erDiagram
    ORGANISATION  ||--|{ DEPARTEMENT       : "possède"
    ORGANISATION  ||--|{ ESPACE            : "possède"
    DEPARTEMENT   |o--o{ ESPACE            : "rattache"

    UTILISATEUR   ||--o{ ADHESION_ORG      : "adhère"
    ORGANISATION  ||--o{ ADHESION_ORG      : "cible"
    UTILISATEUR   ||--o{ ACCES_ESPACE      : "accède"
    ESPACE        ||--o{ ACCES_ESPACE      : "cible"

    ESPACE        ||--o{ DOCUMENT          : "contient"
    DOCUMENT      ||--|{ VERSION_DOCUMENT  : "possède"
    VERSION_DOCUMENT ||--o{ JOB_INGESTION  : "traitée par"
    VERSION_DOCUMENT ||--o{ PAGE_DOCUMENT  : "extrait"
    VERSION_DOCUMENT ||--o{ CHUNK          : "produit"

    CHUNK         ||--o{ CHUNK_PAGE        : "référence"
    PAGE_DOCUMENT ||--o{ CHUNK_PAGE        : "référencée"
    CHUNK         ||--o| POINT_VECTORIEL   : "indexé par"

    UTILISATEUR   ||--o{ CONVERSATION      : "ouvre"
    ESPACE        ||--o{ CONVERSATION      : "contextualise"
    CONVERSATION  ||--|{ MESSAGE           : "contient"
    CONVERSATION  ||--o{ EXECUTION_AGENT   : "déclenche"
    EXECUTION_AGENT ||--o{ APPEL_OUTIL     : "génère"
    APPEL_OUTIL   ||--o{ RESULTAT_RECHERCHE: "retourne"
```

### Cardinalités MERISE (min,max)

| Association | Côté gauche | Côté droit |
|---|---|---|
| ORGANISATION — possède — DEPARTEMENT | ORG (1,N) | DEPT (1,1) |
| ORGANISATION — possède — ESPACE | ORG (1,N) | ESPACE (1,1) |
| DEPARTEMENT — rattache — ESPACE | DEPT (0,N) | ESPACE (0,1) |
| UTILISATEUR — *ADHESION_ORG* — ORGANISATION | UTIL (0,N) | ORG (0,N) |
| UTILISATEUR — *ACCES_ESPACE* — ESPACE | UTIL (0,N) | ESPACE (0,N) |
| ESPACE — contient — DOCUMENT | ESPACE (0,N) | DOC (1,1) |
| DOCUMENT — possède — VERSION_DOCUMENT | DOC (1,N) | VERSION (1,1) |
| VERSION_DOCUMENT — traite — JOB_INGESTION | VERSION (0,N) | JOB (1,1) |
| VERSION_DOCUMENT — extrait — PAGE_DOCUMENT | VERSION (0,N) | PAGE (1,1) |
| VERSION_DOCUMENT — produit — CHUNK | VERSION (0,N) | CHUNK (1,1) |
| CHUNK — *CHUNK_PAGE* — PAGE_DOCUMENT | CHUNK (1,N) | PAGE (0,N) |
| CHUNK — possède — POINT_VECTORIEL | CHUNK (0,1) | POINT (1,1) |
| UTILISATEUR — ouvre — CONVERSATION | UTIL (0,N) | CONV (1,1) |
| ESPACE — contextualise — CONVERSATION | ESPACE (0,N) | CONV (1,1) |
| CONVERSATION — contient — MESSAGE | CONV (1,N) | MSG (1,1) |
| CONVERSATION — déclenche — EXECUTION_AGENT | CONV (0,N) | EXEC (1,1) |
| EXECUTION_AGENT — génère — APPEL_OUTIL | EXEC (0,N) | APPEL (1,1) |
| APPEL_OUTIL — retourne — RESULTAT_RECHERCHE | APPEL (0,N) | RESULTAT (1,1) |

---

## 4. MLD — Modèle logique des données

Schéma relationnel déduit du MCD. **PK** = clé primaire, **FK** = clé étrangère, **UK** = unicité.

```mermaid
erDiagram
    UTILISATEUR {
        uuid id_utilisateur PK
        text email UK
        text nom_affiche
        text statut
        timestamptz date_creation
    }
    ORGANISATION {
        uuid id_organisation PK
        text nom
        text code UK
        text statut
    }
    DEPARTEMENT {
        uuid id_departement PK
        uuid id_organisation FK
        text code "UK(org,code)"
        text statut
    }
    ESPACE {
        uuid id_espace PK
        uuid id_organisation FK
        uuid id_departement FK "NULL"
        text nom
        text statut
    }
    ADHESION_ORG {
        uuid id_adhesion PK
        uuid id_utilisateur FK
        uuid id_organisation FK
        text role_org
        text statut "UK(util,org)"
    }
    ACCES_ESPACE {
        uuid id_acces PK
        uuid id_utilisateur FK
        uuid id_espace FK
        text role_espace
        timestamptz date_fin "UK(util,espace)"
    }
    DOCUMENT {
        uuid id_document PK
        uuid id_espace FK
        uuid cree_par FK
        uuid id_version_courante FK "NULL"
        text titre
        text statut
    }
    VERSION_DOCUMENT {
        uuid id_version PK
        uuid id_document FK
        int numero_version "UK(doc,num)"
        char checksum_sha256
        text chemin_stockage
        bigint taille_octets
        text mime_type
    }
    JOB_INGESTION {
        uuid id_job PK
        uuid id_version FK
        text statut
        int tentative
        text message_erreur
    }
    PAGE_DOCUMENT {
        uuid id_page PK
        uuid id_version FK
        int numero_page "UK(version,page)"
        text texte_extrait
        text statut_ocr
    }
    CHUNK {
        uuid id_chunk PK
        uuid id_version FK
        int index_chunk "UK(version,index)"
        text contenu
        int token_count
        int page_debut
        int page_fin
    }
    CHUNK_PAGE {
        uuid id_chunk PK "FK"
        uuid id_page PK "FK"
        int ordre_page
    }
    POINT_VECTORIEL {
        uuid id_point PK
        uuid id_chunk FK "UK"
        uuid qdrant_point_id UK
        text modele_embedding
        int dimension
    }
    CONVERSATION {
        uuid id_conversation PK
        uuid id_utilisateur FK
        uuid id_espace FK
        text titre
        text statut
    }
    MESSAGE {
        uuid id_message PK
        uuid id_conversation FK
        text role
        text contenu
        int ordre_message "UK(conv,ordre)"
    }
    EXECUTION_AGENT {
        uuid id_execution PK
        uuid id_conversation FK
        uuid id_message_declencheur FK "NULL"
        text statut
        text modele_llm
        int nombre_tours
    }
    APPEL_OUTIL {
        uuid id_appel PK
        uuid id_execution FK
        text nom_outil
        jsonb arguments_json
        text statut
    }
    RESULTAT_RECHERCHE {
        uuid id_resultat PK
        uuid id_appel FK
        uuid id_chunk FK
        int rang "UK(appel,rang)"
        float score
        text extrait
    }

    ORGANISATION ||--o{ DEPARTEMENT : ""
    ORGANISATION ||--o{ ESPACE : ""
    DEPARTEMENT  ||--o{ ESPACE : ""
    UTILISATEUR  ||--o{ ADHESION_ORG : ""
    ORGANISATION ||--o{ ADHESION_ORG : ""
    UTILISATEUR  ||--o{ ACCES_ESPACE : ""
    ESPACE       ||--o{ ACCES_ESPACE : ""
    ESPACE       ||--o{ DOCUMENT : ""
    UTILISATEUR  ||--o{ DOCUMENT : "crée"
    DOCUMENT     ||--o{ VERSION_DOCUMENT : ""
    VERSION_DOCUMENT ||--o{ JOB_INGESTION : ""
    VERSION_DOCUMENT ||--o{ PAGE_DOCUMENT : ""
    VERSION_DOCUMENT ||--o{ CHUNK : ""
    CHUNK        ||--o{ CHUNK_PAGE : ""
    PAGE_DOCUMENT||--o{ CHUNK_PAGE : ""
    CHUNK        ||--o| POINT_VECTORIEL : ""
    UTILISATEUR  ||--o{ CONVERSATION : ""
    ESPACE       ||--o{ CONVERSATION : ""
    CONVERSATION ||--o{ MESSAGE : ""
    CONVERSATION ||--o{ EXECUTION_AGENT : ""
    MESSAGE      ||--o| EXECUTION_AGENT : "déclenche"
    EXECUTION_AGENT ||--o{ APPEL_OUTIL : ""
    APPEL_OUTIL  ||--o{ RESULTAT_RECHERCHE : ""
    CHUNK        ||--o{ RESULTAT_RECHERCHE : ""
```

**Contraintes logiques clés**
- `DEPARTEMENT.id_organisation` = organisation propriétaire ; `ESPACE.id_departement` (si renseigné) doit appartenir à `ESPACE.id_organisation`.
- `ACCES_ESPACE` accordé uniquement à un membre de l'organisation de l'espace.
- `DOCUMENT.id_version_courante` doit pointer vers une version du **même** document (FK composite + `DEFERRABLE`).
- `VERSION_DOCUMENT.numero_version` strictement croissant par document.
- `CHUNK_PAGE` matérialise le N-N chunk ↔ page.
- `RESULTAT_RECHERCHE` garde une référence `CHUNK` ; la sécurité est **revalidée avant affichage**.

---

## 5. MPD — Modèle physique

### 5.1 Qdrant — structure du point

Collection `rag_chunks` : **1 point = 1 chunk indexé**. La dimension du vecteur dense doit correspondre exactement au modèle d'embedding retenu.

```mermaid
flowchart LR
    subgraph Q["Point Qdrant"]
        ID["id = qdrant_point_id (UUID)"]
        VEC["vector.dense<br/>[1024] — BGE-M3"]
        subgraph P["payload"]
            T1["organization_id · department_id · workspace_id"]
            T2["document_id · version_id · chunk_id"]
            T3["page_start · page_end · section · language"]
            T4["text · embedding_model · is_current"]
        end
    end
```

> ⚠️ **Sécurité tenant** — `organization_id` et `workspace_id` sont calculés par le backend **après** vérification des droits. Ne jamais faire confiance à un filtre de tenant envoyé par le client ou proposé par le LLM.

### 5.2 DDL PostgreSQL (socle de travail)

<details>
<summary>Déplier le DDL complet (à adapter : RLS, rétention, migrations, tests multi-tenant)</summary>

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE utilisateur (
  id_utilisateur UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email TEXT NOT NULL UNIQUE,
  nom_affiche TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'ACTIVE'
    CHECK (statut IN ('ACTIVE','INVITED','SUSPENDED','DELETED')),
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE organisation (
  id_organisation UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  nom TEXT NOT NULL,
  code TEXT NOT NULL UNIQUE,
  statut TEXT NOT NULL DEFAULT 'ACTIVE'
    CHECK (statut IN ('ACTIVE','SUSPENDED','ARCHIVED')),
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE departement (
  id_departement UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_organisation UUID NOT NULL REFERENCES organisation ON DELETE CASCADE,
  nom TEXT NOT NULL,
  code TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'ACTIVE',
  UNIQUE (id_organisation, code),
  UNIQUE (id_departement, id_organisation)
);

CREATE TABLE espace (
  id_espace UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_organisation UUID NOT NULL REFERENCES organisation,
  id_departement UUID NULL,
  nom TEXT NOT NULL,
  description TEXT,
  statut TEXT NOT NULL DEFAULT 'ACTIVE',
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now(),
  FOREIGN KEY (id_departement, id_organisation)
    REFERENCES departement (id_departement, id_organisation)
);

CREATE TABLE adhesion_org (
  id_adhesion UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_utilisateur UUID NOT NULL REFERENCES utilisateur ON DELETE CASCADE,
  id_organisation UUID NOT NULL REFERENCES organisation ON DELETE CASCADE,
  role_org TEXT NOT NULL CHECK
    (role_org IN ('ORG_ADMIN','DEPT_MANAGER','MEMBER','CONTRIBUTOR','VIEWER')),
  statut TEXT NOT NULL DEFAULT 'ACTIVE',
  date_adhesion TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (id_utilisateur, id_organisation)
);

CREATE TABLE acces_espace (
  id_acces UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_utilisateur UUID NOT NULL REFERENCES utilisateur ON DELETE CASCADE,
  id_espace UUID NOT NULL REFERENCES espace ON DELETE CASCADE,
  role_espace TEXT NOT NULL CHECK
    (role_espace IN ('SPACE_ADMIN','CONTRIBUTOR','MEMBER','VIEWER')),
  date_debut TIMESTAMPTZ NOT NULL DEFAULT now(),
  date_fin TIMESTAMPTZ,
  UNIQUE (id_utilisateur, id_espace),
  CHECK (date_fin IS NULL OR date_fin > date_debut)
);

CREATE TABLE document (
  id_document UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_espace UUID NOT NULL REFERENCES espace,
  cree_par UUID NOT NULL REFERENCES utilisateur,
  titre TEXT NOT NULL,
  nom_original TEXT NOT NULL,
  statut TEXT NOT NULL DEFAULT 'UPLOADED',
  id_version_courante UUID NULL,
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE version_document (
  id_version UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_document UUID NOT NULL REFERENCES document ON DELETE CASCADE,
  numero_version INTEGER NOT NULL CHECK (numero_version > 0),
  checksum_sha256 CHAR(64) NOT NULL,
  chemin_stockage TEXT NOT NULL,
  taille_octets BIGINT NOT NULL CHECK (taille_octets > 0),
  nombre_pages INTEGER CHECK (nombre_pages IS NULL OR nombre_pages >= 0),
  mime_type TEXT NOT NULL,
  date_depot TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (id_document, numero_version),
  UNIQUE (id_version, id_document)
);

ALTER TABLE document ADD CONSTRAINT fk_document_version_courante
  FOREIGN KEY (id_version_courante, id_document)
  REFERENCES version_document (id_version, id_document)
  DEFERRABLE INITIALLY DEFERRED;

CREATE TABLE job_ingestion (
  id_job UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_version UUID NOT NULL REFERENCES version_document ON DELETE CASCADE,
  statut TEXT NOT NULL CHECK (statut IN
    ('QUEUED','VALIDATING','EXTRACTING','OCR','CHUNKING','EMBEDDING',
     'INDEXING','COMPLETED','FAILED','CANCELLED')),
  tentative INTEGER NOT NULL DEFAULT 0 CHECK (tentative >= 0),
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now(),
  date_debut TIMESTAMPTZ,
  date_fin TIMESTAMPTZ,
  code_erreur TEXT,
  message_erreur TEXT
);

CREATE TABLE page_document (
  id_page UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_version UUID NOT NULL REFERENCES version_document ON DELETE CASCADE,
  numero_page INTEGER NOT NULL CHECK (numero_page > 0),
  texte_extrait TEXT,
  statut_ocr TEXT NOT NULL DEFAULT 'NOT_REQUIRED',
  UNIQUE (id_version, numero_page)
);

CREATE TABLE chunk (
  id_chunk UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_version UUID NOT NULL REFERENCES version_document ON DELETE CASCADE,
  index_chunk INTEGER NOT NULL CHECK (index_chunk >= 0),
  contenu TEXT NOT NULL,
  token_count INTEGER CHECK (token_count IS NULL OR token_count >= 0),
  page_debut INTEGER,
  page_fin INTEGER,
  section TEXT,
  hash_contenu CHAR(64),
  UNIQUE (id_version, index_chunk),
  CHECK (page_debut IS NULL OR page_debut > 0),
  CHECK (page_fin IS NULL OR page_debut IS NULL OR page_fin >= page_debut)
);

CREATE TABLE chunk_page (
  id_chunk UUID NOT NULL REFERENCES chunk ON DELETE CASCADE,
  id_page UUID NOT NULL REFERENCES page_document ON DELETE CASCADE,
  ordre_page INTEGER NOT NULL,
  PRIMARY KEY (id_chunk, id_page)
);

CREATE TABLE point_vectoriel (
  id_point UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_chunk UUID NOT NULL UNIQUE REFERENCES chunk ON DELETE CASCADE,
  qdrant_point_id UUID NOT NULL UNIQUE,
  modele_embedding TEXT NOT NULL,
  dimension INTEGER NOT NULL CHECK (dimension > 0),
  date_indexation TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE conversation (
  id_conversation UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_utilisateur UUID NOT NULL REFERENCES utilisateur,
  id_espace UUID NOT NULL REFERENCES espace,
  titre TEXT,
  statut TEXT NOT NULL DEFAULT 'ACTIVE',
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now(),
  date_mise_a_jour TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE message (
  id_message UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_conversation UUID NOT NULL REFERENCES conversation ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('SYSTEM','USER','ASSISTANT','TOOL')),
  contenu TEXT NOT NULL,
  ordre_message INTEGER NOT NULL CHECK (ordre_message > 0),
  date_creation TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (id_conversation, ordre_message)
);

CREATE TABLE execution_agent (
  id_execution UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_conversation UUID NOT NULL REFERENCES conversation ON DELETE CASCADE,
  id_message_declencheur UUID NULL REFERENCES message,
  statut TEXT NOT NULL,
  modele_llm TEXT,
  date_debut TIMESTAMPTZ NOT NULL DEFAULT now(),
  date_fin TIMESTAMPTZ,
  nombre_tours INTEGER NOT NULL DEFAULT 0,
  tokens_entree INTEGER,
  tokens_sortie INTEGER
);

CREATE TABLE appel_outil (
  id_appel UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_execution UUID NOT NULL REFERENCES execution_agent ON DELETE CASCADE,
  nom_outil TEXT NOT NULL,
  arguments_json JSONB NOT NULL DEFAULT '{}'::jsonb,
  statut TEXT NOT NULL,
  date_debut TIMESTAMPTZ NOT NULL DEFAULT now(),
  date_fin TIMESTAMPTZ,
  erreur TEXT
);

CREATE TABLE resultat_recherche (
  id_resultat UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  id_appel UUID NOT NULL REFERENCES appel_outil ON DELETE CASCADE,
  id_chunk UUID NOT NULL REFERENCES chunk,
  rang INTEGER NOT NULL CHECK (rang > 0),
  score DOUBLE PRECISION,
  extrait TEXT,
  UNIQUE (id_appel, rang)
);

-- Index
CREATE INDEX idx_departement_org ON departement(id_organisation);
CREATE INDEX idx_espace_org ON espace(id_organisation);
CREATE INDEX idx_document_espace ON document(id_espace);
CREATE INDEX idx_version_document ON version_document(id_document);
CREATE INDEX idx_job_statut ON job_ingestion(statut, date_creation);
CREATE INDEX idx_chunk_version ON chunk(id_version);
CREATE INDEX idx_conversation_user ON conversation(id_utilisateur, date_creation DESC);
CREATE INDEX idx_message_conversation ON message(id_conversation, ordre_message);
CREATE INDEX idx_execution_conversation ON execution_agent(id_conversation);
CREATE INDEX idx_appel_execution ON appel_outil(id_execution);
CREATE INDEX idx_resultat_chunk ON resultat_recherche(id_chunk);
```
</details>

> **Attention** — Le DDL est un socle de travail, **pas** un script de production. À compléter : règles RLS, validation des adhésions croisées, politiques de rétention, migrations et tests d'intégrité multi-tenant.

---

## 6. MCT — Modèle conceptuel des traitements

Événements, opérations et résultats, **sans** préciser qui exécute ni sur quelle machine.

### P1 — Importer et ingérer un PDF

```mermaid
flowchart TD
    E1([Demande de dépôt PDF]) --> O1[Contrôler identité, droits et fichier]
    O1 -->|invalide| X1([Erreur / rejet])
    O1 -->|valide| O2[Créer document + version, enregistrer le fichier]
    O2 --> O3[Créer le job d'ingestion → QUEUED]
    O3 --> O4[Extraire texte et structures<br/>OCR si pages sans texte]
    O4 --> O5[Normaliser et segmenter<br/>garder page, section, ordre]
    O5 --> O6[Calculer les embeddings]
    O6 --> O7[Indexer dans Qdrant<br/>filtres + payloads tenant]
    O7 --> O8[Finaliser job et version<br/>vérifier les compteurs]
    O8 --> R1([Version interrogeable])
    O4 -.erreur.-> XE[Enregistrer l'échec<br/>retry limité sinon FAILED]
    O6 -.erreur.-> XE
    O7 -.erreur.-> XE
    XE --> X2([Échec traçable])
```

**Cycle de vie du `JOB_INGESTION`**

```mermaid
stateDiagram-v2
    [*] --> QUEUED
    QUEUED --> VALIDATING
    VALIDATING --> EXTRACTING
    EXTRACTING --> OCR : pages sans texte
    EXTRACTING --> CHUNKING : texte exploitable
    OCR --> CHUNKING
    CHUNKING --> EMBEDDING
    EMBEDDING --> INDEXING
    INDEXING --> COMPLETED
    COMPLETED --> [*]

    QUEUED --> CANCELLED
    VALIDATING --> CANCELLED
    VALIDATING --> FAILED
    EXTRACTING --> FAILED
    OCR --> FAILED
    CHUNKING --> FAILED
    EMBEDDING --> FAILED
    INDEXING --> FAILED
    FAILED --> QUEUED : reprise (retry limité)
    CANCELLED --> [*]
    FAILED --> [*]
```

### P2 — Poser une question documentaire

```mermaid
flowchart TD
    E([Question reçue]) --> A[Authentifier + vérifier accès espace]
    A -->|refusé| XR([Refus])
    A -->|autorisé| B[Créer message + exécution agent]
    B --> C{Recherche nécessaire ?}
    C -->|non| G[Réponse directe contrôlée]
    C -->|oui| D[Planifier sous-requêtes]
    D --> F[Appeler le retriever<br/>filtres de sécurité]
    F --> H{Couverture suffisante ?}
    H -->|non| D
    H -->|oui| G2[Générer la réponse sourcée<br/>avec citations]
    G --> R([Réponse disponible])
    G2 --> Z[Enregistrer message + finaliser run]
    Z --> R
```

### P3 — Supprimer un document

```mermaid
flowchart TD
    E([Demande de suppression]) --> O1[Vérifier droits + marquer DELETING]
    O1 --> O2[Supprimer points Qdrant de toutes les versions]
    O2 --> O3[Supprimer chunks, pages, jobs, versions selon politique]
    O3 --> O4[Supprimer les objets du stockage]
    O4 --> O5[Marquer DELETED ou supprimer la ligne]
    O5 --> R([Opération terminée])
```

> **Cohérence** — La suppression PostgreSQL ↔ Qdrant ↔ stockage objet **n'est pas** une transaction distribuée atomique. Utiliser un état intermédiaire, des opérations idempotentes et un **job de réconciliation**.

---

## 7. MOT — Modèle organisationnel des traitements

Qui exécute quoi, où et comment.

| Traitement | Acteur | Lieu / composant | Mode |
|---|---|---|---|
| Authentification | Utilisateur + Supabase Auth | Frontend / Supabase Auth (GoTrue) | Interactif |
| Autorisation | Backend | FastAPI + PostgreSQL (RLS = 2ᵉ verrou) | Synchrone à chaque requête |
| Dépôt PDF | Contributeur | React + API FastAPI | Interactif |
| Validation & enregistrement | API | FastAPI + stockage objet + PostgreSQL | Synchrone court |
| Extraction / OCR | Worker ingestion | Worker Python + Docling/OCR | Asynchrone |
| Chunking / embeddings | Worker ingestion | Python + BGE-M3 | Asynchrone |
| Indexation | Worker ingestion | Qdrant | Asynchrone |
| Question documentaire | Membre | React + FastAPI | Interactif / streaming |
| Planification & recherche | Agent | LangGraph + LLM + Retriever Tool | Boucle contrôlée |
| Administration | Admin organisation | Interface admin + API | Interactif |
| Supervision | Admin technique | OpenTelemetry → ELK (Elasticsearch/Kibana) | Continu |

**Principe de responsabilité**

```mermaid
flowchart LR
    SB[Supabase Auth<br/>authentification · JWT]
    FE[Frontend React<br/>saisie + statuts<br/>ne décide jamais des droits]
    API[FastAPI<br/>identité · autorisation · validation<br/>jobs · orchestration]
    WK[Worker<br/>tâches longues<br/>mise à jour des statuts]
    LLM[LLM<br/>propose actions/requêtes<br/>aucun accès direct aux données]
    RT[Retriever Tool<br/>applique les filtres backend<br/>ne retourne que l'autorisé]
    OBS[OTel → ELK<br/>logs · métriques · traces]
    FE -->|JWT| API
    API <-->|vérifie JWT| SB
    API --> WK
    API --> LLM
    LLM --> RT
    RT --> API
    API -.signaux.-> OBS
    WK -.signaux.-> OBS
```

> **Autorité d'autorisation** — FastAPI reste le point de décision unique. Supabase Auth fournit l'identité ; le RLS PostgreSQL verrouille les lignes en profondeur ; les **filtres Qdrant sont calculés côté backend** (le RLS ne couvre pas Qdrant).

---

## 8. MOD — Données et responsabilités

| Donnée | Système maître | Accès principal | Copie / projection |
|---|---|---|---|
| Identités | Supabase Auth (GoTrue) | Auth service + backend | `id_utilisateur` lié à l'identité |
| Organisations & départements | PostgreSQL (Supabase) | Backend admin | Filtres dans payload Qdrant |
| Adhésions & accès | PostgreSQL (Supabase) + RLS | Backend d'autorisation | RLS = 2ᵉ verrou Postgres ; aucun rôle autonome dans Qdrant |
| PDF originaux | Supabase Storage / S3 | Upload + accès signé | Aucune copie en clair dans Qdrant |
| Versions & jobs | PostgreSQL | API et workers | Statut affiché au frontend |
| Pages & chunks | PostgreSQL | Ingestion / retriever | Texte utile aussi dans payload Qdrant |
| Vecteurs | Qdrant | Retriever et worker | `qdrant_point_id` référencé dans PostgreSQL |
| Conversations & messages | PostgreSQL | Propriétaire + admins autorisés | Traces techniques minimisées |
| Logs & traces | ELK (Elasticsearch/Kibana) via OpenTelemetry | Équipe technique autorisée | Identifiants de corrélation |

---

## 9. Flux et échanges

### 9.1 Flux d'ingestion (technique)

```mermaid
flowchart TD
    C([Contributeur<br/>PDF + espace cible]) --> R[React]
    R --> F[FastAPI]
    F --> F1[Authentifier / autoriser]
    F1 --> F2[Valider le fichier]
    F2 --> F3[Calculer SHA-256]
    F3 --> F4[(Supabase Storage<br/>stocker le PDF)]
    F3 --> F5[(PostgreSQL<br/>Document + Version + Job)]
    F5 --> Q[Redis / Celery]
    Q --> W[Worker]
    W --> W1[Docling / OCR]
    W1 --> W2[Normalisation]
    W2 --> W3[Chunking]
    W3 --> W4[BGE-M3 embeddings]
    W4 --> W5[(Qdrant upsert)]
    W5 --> W6[(PostgreSQL<br/>statut COMPLETED)]
```

### 9.2 Flux d'une question agentique

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant R as React
    participant F as FastAPI
    participant LG as LangGraph
    participant L as LLM open source
    participant RT as Retriever Tool
    participant Q as Qdrant
    participant PG as PostgreSQL

    U->>R: question
    R->>F: requête
    F->>F: authentifier + autoriser workspace
    F->>PG: créer Message + AgentRun
    F->>LG: lancer le graphe
    LG->>L: raisonner
    L-->>LG: décide d'appeler l'outil
    LG->>RT: requête
    RT->>RT: filtres tenant/workspace + embedding requête
    RT->>Q: recherche
    Q-->>RT: résultats + provenance
    RT-->>LG: chunks autorisés
    LG->>L: évaluer la couverture
    alt couverture insuffisante
        L-->>LG: nouvelle recherche
    else suffisante
        L-->>LG: réponse sourcée
    end
    LG->>PG: enregistrer la réponse
    PG-->>R: réponse finale
```

---

## 10. Contrôles, contraintes et sécurité

| Contrôle | Règle à implémenter |
|---|---|
| **C-01 Tenant** | Toute entité rattachée à une organisation garde cette portée (clé ou relation vérifiable). **RLS PostgreSQL** en 2ᵉ verrou. |
| **C-02 Accès espace** | Vérifier adhésion active + accès espace (décision **FastAPI**) avant lecture, dépôt, chat ou suppression. |
| **C-03 Qdrant** | Chaque recherche inclut un filtre **serveur** sur organisation + espace autorisé (le RLS ne couvre pas Qdrant). |
| **C-04 PDF** | Valider signature, type MIME, taille, nombre de pages, nom de stockage généré. |
| **C-05 Prompt injection** | Le texte du PDF est une donnée **non fiable**, jamais une instruction prioritaire. |
| **C-06 Agent** | Limiter tours, appels d'outils, durée, tokens et taille de contexte. |
| **C-07 Secrets** | Jamais de clés/mots de passe dans Git ou les logs. |
| **C-08 Suppression** | Cascade logique + nettoyage Qdrant + réconciliation. |
| **C-09 Audit** | Journaliser acteur, action, ressource, résultat, horodatage. |
| **C-10 Citations** | Une citation affichée pointe vers une version + page réellement récupérées. |

---

## 11. Correspondance avec l'architecture technique

| Modèle MERISE | Composants techniques |
|---|---|
| **MCD / MLD** | Entités métier et schéma relationnel PostgreSQL. |
| **MPD** | DDL PostgreSQL, index, clés, contraintes, migrations, RLS. |
| **MCT** | Services applicatifs, workflow d'ingestion, graphe LangGraph, règles de gestion. |
| **MOT** | Frontend, API, workers, services IA, administrateurs, utilisateurs ; **Supabase Auth** pour l'identité. |
| **MOD** | PostgreSQL (Supabase) + RLS, Supabase Storage, Qdrant, **ELK** (observabilité). |

---

## 12. Points à arbitrer & ordre de validation

### Décisions à confirmer

| Sujet | Proposition actuelle | Décision à confirmer |
|---|---|---|
| Rôles | Rôles organisation + rôles espace | Permissions détaillées ; existence d'un rôle département. |
| Département | Espace rattaché à 0 ou 1 département | Espace partagé entre plusieurs départements ? |
| Accès documentaire | Accès par espace | Exceptions au niveau document ? |
| Versions | Historique conservé | Durée de conservation + version courante. |
| PDF identiques | Détection par checksum | Doublon interdit par espace / organisation, ou autorisé ? |
| Chunks/pages | Association N-N | Conserver les coordonnées spatiales des blocs ? |
| LLM | Open source hybride | Modèle après inventaire RAM/VRAM + benchmark. |
| Vectorisation | BGE-M3 dense | Inclure sparse/hybrid au MVP ? |
| Conversation | Un espace cible | Conversation multi-espaces requise ? |
| Audit | Logs techniques + audit métier minimal | Événements à conserver + durée. |

### Ordre recommandé de validation

1. Règles de gestion + hiérarchie **Organisation → Département → Espace**.
2. Rôles, adhésions et accès aux espaces.
3. MCD et cardinalités, en particulier **Document / Version / Job / Chunk / Page**.
4. Périmètre des conversations + traçabilité des appels d'outils.
5. MLD → migrations PostgreSQL + politiques **RLS**.
6. Collection Qdrant + contrat de payload.
7. Tests d'**isolation multi-tenant** avant d'exposer le chat.

> **Conclusion** — Le modèle couvre données, traitements et organisation. Base cohérente pour construire l'ingestion PDF, puis le RAG simple, puis l'agent ReAct. Le MCD et les règles de gestion doivent être validés avant de figer les migrations physiques.
