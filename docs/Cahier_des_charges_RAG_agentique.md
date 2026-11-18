# Cahier des charges — Système RAG agentique *Enterprise*

> Conception et développement d'une plateforme documentaire intelligente à l'échelle d'une organisation.
> Document de référence pour le développement, les tests et l'évaluation du projet.

| Élément | Description |
|---|---|
| **Nature** | Cahier des charges fonctionnel et technique |
| **Version** | 1.1 — *màj : ELK pour l'observabilité, Supabase Auth/RLS pour l'identité et les droits* |
| **Date** | 18 novembre 2026 |
| **Statut** | Document de cadrage — base de conception et de réalisation |
| **Périmètre** | MVP académique évolutif vers une plateforme Enterprise |
| **Langue** | Français |

> **Orientation retenue** — Architecture Enterprise multi-organisations, modèles open source, exécution hybride (local + cloud), ingestion PDF et agent conversationnel ReAct.

### Décisions d'architecture v1.1

| Sujet | Avant (v1.0) | Après (v1.1) | Motif |
|---|---|---|---|
| **Observabilité** | OpenTelemetry + Grafana Cloud | **OpenTelemetry → ELK** (Elasticsearch + Kibana) | OTel reste l'instrumentation ; ELK devient le backend de logs + dashboards (écran diagnostic). |
| **Identité & rôles** | « IdP ou Supabase Auth » | **Supabase Auth** (identité) + **PostgreSQL/RLS** (rôles) | Supabase gère déjà le stockage ; on y centralise auth, rôles et RLS. |
| **Autorité d'autorisation** | Backend | **Backend (FastAPI) inchangé** | Supabase RLS ne protège pas Qdrant : la décision d'accès reste côté serveur. |

---

## Sommaire

1. [Contexte et problématique](#1-contexte-et-problématique)
2. [Objectifs et résultats attendus](#2-objectifs-et-résultats-attendus)
3. [Périmètre fonctionnel](#3-périmètre-fonctionnel)
4. [Acteurs, rôles et droits d'accès](#4-acteurs-rôles-et-droits-daccès)
5. [Exigences fonctionnelles et non fonctionnelles](#5-exigences-fonctionnelles-et-non-fonctionnelles)
6. [Architecture technique cible](#6-architecture-technique-cible)
7. [Module d'ingestion PDF](#7-module-dingestion-pdf)
8. [Module RAG et agent ReAct](#8-module-rag-et-agent-react)
9. [Données et persistance](#9-données-et-persistance)
10. [Interfaces et API](#10-interfaces-et-api)
11. [Sécurité, confidentialité et gouvernance](#11-sécurité-confidentialité-et-gouvernance)
12. [Observabilité et exploitation (ELK)](#12-observabilité-et-exploitation-elk)
13. [Stratégie de tests et critères d'acceptation](#13-stratégie-de-tests-et-critères-dacceptation)
14. [Plan de réalisation](#14-plan-de-réalisation)
15. [Risques et évolutions](#15-risques-et-évolutions)

---

## 1. Contexte et problématique

La plateforme centralise des documents PDF, les transforme en contenus indexés et permet de poser des questions en langage naturel pour obtenir des réponses **fondées sur les documents autorisés**.

La particularité est le **RAG agentique** : le LLM peut décider de déclencher une recherche, reformuler ou décomposer une question en sous-requêtes, exploiter plusieurs résultats et relancer une recherche si le contexte est insuffisant. L'orchestration suit un graphe de contrôle inspiré du pattern **ReAct**, sans exposer les chaînes de raisonnement internes.

**Problème** — La recherche manuelle dans de gros volumes documentaires est lente et dépend de la connaissance préalable des documents ; les assistants généralistes produisent des réponses non vérifiables et ignorent les contenus internes.

**Solution** — Espace documentaire sécurisé, pipeline d'ingestion (extraction → normalisation → segmentation → vectorisation), base vectorielle, agent qui choisit quand/comment chercher, réponses avec références et numéros de page, administration multi-tenant.

---

## 2. Objectifs et résultats attendus

**Objectif général** — Plateforme documentaire intelligente, sécurisée et extensible, répondant à des questions à partir de PDF en combinant recherche sémantique, LLM open source et orchestration agentique.

**Objectifs spécifiques** — Dépôt/classement/suppression contrôlée ; extraction + OCR ; comparaison de stratégies de chunking et d'embeddings ; indexation avec provenance ; retriever exposé comme outil du LLM ; agent décomposant les questions complexes ; **isolation stricte** org/département/espace ; mesure qualité/latence/robustesse/coût.

| Résultat | Description | Preuve attendue |
|---|---|---|
| Pipeline d'ingestion | PDF → chunks indexés | Tests et traces d'ingestion |
| RAG de base | Recherche et réponse sourcée | Démonstration avec citations |
| Agent RAG | Décisions de recherche, appels d'outils multiples | Journal d'exécution contrôlé |
| Application web | Gestion documentaire + chat | Scénarios utilisateurs |
| Évaluation | Comparaison RAG simple / agentique | Jeu de tests + rapport |

---

## 3. Périmètre fonctionnel

```mermaid
flowchart LR
    subgraph IN["✅ Inclus (MVP)"]
        A1[Organisations / départements / espaces]
        A2[Comptes, rôles, permissions]
        A3[Import PDF + suivi traitement]
        A4[Extraction, OCR, normalisation, chunking]
        A5[Embeddings + indexation Qdrant]
        A6[Recherche dense + chat sourcé]
        A7[Agent ReAct + retriever contrôlé]
        A8[Historique + journalisation]
        A9[Administration + observabilité de base]
    end
    subgraph OUT["❌ Hors périmètre v1"]
        B1[Édition collaborative des PDF]
        B2[Compréhension avancée images/graphiques]
        B3[Connecteurs SharePoint / Drive / GED]
        B4[Formats non-PDF]
        B5[Fine-tuning du LLM]
        B6[HA multi-région / DRP industriel]
        B7[SLA contractuel / certification]
    end
```

> Les fonctionnalités hors périmètre pourront être ajoutées **après** validation du MVP ; elles ne doivent pas retarder le pipeline PDF ni le moteur RAG.

---

## 4. Acteurs, rôles et droits d'accès

Les rôles définissent des **profils de permission**. L'autorisation effective tient compte de l'**organisation**, du **département**, de l'**espace documentaire**, de la **propriété du document** et des restrictions spécifiques.

### 4.1 Rôles

| Acteur / rôle | Responsabilités principales |
|---|---|
| Super administrateur plateforme | Gère la plateforme, les organisations, les paramètres globaux. |
| Administrateur d'organisation | Gère utilisateurs, départements, espaces et politiques de son organisation. |
| Responsable de département | Administre membres et documents autorisés de son département. |
| Contributeur | Importe et gère les documents dans ses espaces autorisés. |
| Membre | Consulte les documents autorisés et interroge l'assistant. |
| Lecteur (Viewer) | Accès en lecture seule aux contenus et conversations autorisés. |

### 4.2 Modèle hiérarchique d'accès

```mermaid
flowchart TD
    SA[Super Admin plateforme] --> ORG[Organisation]
    ORG --> OA[Admin organisation]
    ORG --> DEPT[Département]
    DEPT --> RD[Responsable département]
    DEPT --> ESP[Espace documentaire]
    ORG --> ESP
    ESP --> DOC[Document + versions]
    ESP --> RolesEsp[Contributeur · Membre · Viewer]
    DOC -. propriété .-> Contrib[Contributeur créateur]
```

### 4.3 Délégation à Supabase — identité, rôles et RLS

**Décision** — L'**authentification** et le **stockage des rôles** sont délégués à **Supabase**. Supabase = PostgreSQL managé + Auth (GoTrue) + Storage.

| Préoccupation | Qui gère | Comment |
|---|---|---|
| Authentification (qui es-tu) | **Supabase Auth** | Login/OAuth/MFA, émission du JWT vérifié côté backend. |
| Rôles & adhésions (données) | **PostgreSQL (Supabase)** | Tables `organizations / departments / workspaces / memberships`. |
| Isolation des données Postgres | **RLS Supabase** | 2ᵉ verrou (defense-in-depth) sur les lignes Postgres. |
| **Décision d'autorisation** | **Backend FastAPI** | Résout la permission effective et l'applique sur **tous** les chemins. |
| Filtres de recherche vectorielle | **Backend FastAPI** | Qdrant n'est **pas** couvert par le RLS → filtres calculés côté serveur. |
| Accès fichiers | **Backend FastAPI** | Émission d'URL signées après vérification des droits. |


---

## 5. Exigences fonctionnelles et non fonctionnelles

### 5.1 Exigences fonctionnelles

| ID | Fonction | Exigence | Priorité |
|---|---|---|---|
| RF-01 | Authentification | Connexion/déconnexion sécurisée (Supabase Auth). | Haute |
| RF-02 | Organisations | Le super admin crée/consulte/modifie/désactive une organisation. | Haute |
| RF-03 | Départements | Un admin gère les départements de son organisation. | Haute |
| RF-04 | Espaces | Les utilisateurs autorisés créent/consultent des espaces. | Haute |
| RF-05 | Import PDF | Un contributeur dépose un PDF dans un espace autorisé. | Haute |
| RF-06 | Validation PDF | Vérification type, taille, intégrité, limites. | Haute |
| RF-07 | Traitement asynchrone | Création d'une tâche d'ingestion + exposition de l'état. | Haute |
| RF-08 | Extraction | Texte, pages et structures détectables. | Haute |
| RF-09 | OCR | OCR des pages numérisées selon le besoin. | Moyenne |
| RF-10 | Chunking | Segmentation en conservant la provenance. | Haute |
| RF-11 | Embeddings | Un vecteur par chunk indexable. | Haute |
| RF-12 | Indexation | Vecteurs + métadonnées dans Qdrant. | Haute |
| RF-13 | Recherche | Passages des **seuls** documents autorisés. | Haute |
| RF-14 | Chat documentaire | Question en langage naturel. | Haute |
| RF-15 | Agent | Décide de chercher, reformuler, décomposer. | Haute |
| RF-16 | Réponse sourcée | Documents et pages utilisés affichés. | Haute |
| RF-17 | Historique | Retrouver ses conversations autorisées. | Moyenne |
| RF-18 | Suppression | Retire données indexées et références associées. | Haute |
| RF-19 | Journalisation | Événements techniques et de sécurité vers ELK. | Moyenne |
| RF-20 | Évaluation | Comparer RAG simple et agentique. | Haute |

### 5.2 Exigences non fonctionnelles

| Catégorie | Exigence |
|---|---|
| Sécurité | Contrôle d'accès côté serveur, séparation des tenants, secrets hors du code, HTTPS. |
| Confidentialité | Les documents d'une organisation ne sont jamais accessibles à une autre sans autorisation explicite. |
| Performance | Importation asynchrone ; latences mesurées sur un corpus de référence. |
| Disponibilité | Indisponibilités signalées ; reprise des tâches échouées. |
| Évolutivité | LLM, embeddings, stockage, vector store **remplaçables via interfaces**. |
| Maintenabilité | Architecture modulaire, typage, documentation, tests automatisés. |
| Traçabilité | Chaque chunk conserve document, page, section et identifiants de citation. |
| Portabilité | Services lançables en **Docker Compose** (dev). |
| Accessibilité | Interface web ordinateur + tablette ; messages d'erreur compréhensibles. |

---

## 6. Architecture technique cible

### 6.1 Vue d'ensemble

```mermaid
flowchart TB
    U([Utilisateur]) --> FE[React + TypeScript]
    FE -->|JWT| API[FastAPI<br/>point de contrôle métier]

    subgraph IDN["Identité & accès — Supabase"]
        AUTH[Supabase Auth<br/>GoTrue · JWT · MFA]
    end
    API <-->|vérifie JWT / claims| AUTH

    subgraph DATA["Persistance"]
        PG[(PostgreSQL + RLS<br/>orgs, rôles, docs, jobs, convs)]
        QD[(Qdrant<br/>vecteurs + payloads)]
        ST[(Supabase Storage / S3<br/>PDF originaux)]
    end
    API -->|CRUD + RLS| PG
    API -->|filtres tenant calculés backend| QD
    API -->|URL signées| ST

    subgraph ING["Ingestion asynchrone"]
        MQ[Redis + Celery]
        WK[Worker<br/>Docling · OCR · BGE-M3]
    end
    API --> MQ --> WK
    WK --> QD
    WK --> PG
    WK --> ST

    subgraph AGT["Orchestration agentique"]
        LG[LangGraph]
        LLM[LLM open source<br/>Ollama / vLLM]
        RT[Retriever Tool]
    end
    API --> LG --> LLM
    LLM --> RT
    RT -->|filtres obligatoires| QD

    subgraph OBS["Observabilité — OTel → ELK"]
        OT[OpenTelemetry Collector]
        ES[(Elasticsearch)]
        KB[Kibana]
    end
    API -.signaux.-> OT
    WK -.signaux.-> OT
    LG -.signaux.-> OT
    OT --> ES --> KB
```

### 6.2 Pile technologique

| Couche | Technologie | Responsabilité |
|---|---|---|
| Interface | React + TypeScript | Dashboard, documents, administration, chat. |
| API | Python + FastAPI | **Point de contrôle** : auth applicative, validation, endpoints, orchestration. |
| Orchestration agent | LangGraph | État, décisions, transitions, appels d'outils, limites de boucle. |
| LLM | Open source via Ollama (dev) ; vLLM si GPU | Compréhension, planification, génération. |
| Embeddings | BAAI/bge-m3 | Vectorisation multilingue (chunks + requêtes). |
| Reranking | Cross-encoder multilingue (à évaluer) | Réordonnancement des passages. |
| Vector store | Qdrant | Recherche vectorielle + filtres métadonnées. |
| **Identité** | **Supabase Auth (GoTrue)** | Authentification, JWT, MFA. |
| Base relationnelle | **PostgreSQL (Supabase) + RLS** | Comptes, orgs, documents, jobs, conversations. |
| Stockage fichiers | Supabase Storage ou S3 compatible | PDF originaux (derrière interface de stockage). |
| Queue / workers | Redis + Celery | Ingestion asynchrone et reprises. |
| Extraction PDF | Docling ; PyMuPDF en complément | Texte, pages, structures. |
| OCR | Tesseract ou moteur local | Pages scannées. |
| **Observabilité** | **OpenTelemetry → ELK (Elasticsearch + Kibana)** | Logs, métriques, traces, dashboards. |

### 6.3 Exécution hybride & abstraction

Modèles open source privilégiés ; traitements sensibles (extraction, embeddings, LLM) exécutables **localement ou sur infrastructure contrôlée**. Cloud réservé aux fonctions qui simplifient l'exploitation (stockage, observabilité). **Aucun document** envoyé à un fournisseur externe de modèle sans politique explicite.

Le backend définit des **interfaces** pour : fournisseur LLM, fournisseur d'embeddings, stockage de fichiers, moteur vectoriel → pas de couplage à un fournisseur unique.

---

## 7. Module d'ingestion PDF

### 7.1 Workflow

```mermaid
flowchart TD
    R([1. Réception<br/>upload + espace cible]) --> V[2. Validation<br/>type réel, signature, taille, limites]
    V -->|rejet| X([Erreur explicite])
    V --> S[3. Stockage<br/>SHA-256 + bucket privé]
    S --> Q[4. Mise en file<br/>job QUEUED]
    Q --> E[5. Extraction<br/>texte, pages, titres, tableaux]
    E --> O[6. OCR<br/>pages sans texte exploitable]
    O --> N[7. Normalisation<br/>nettoyage sans perte de structure]
    N --> C[8. Chunking<br/>structure-based + récursif]
    C --> EM[9. Embeddings<br/>BGE-M3 → vecteurs denses]
    EM --> IX[10. Indexation<br/>points + payloads Qdrant]
    IX --> F[11. Finalisation<br/>compteurs + statut]
    F --> OK([Document interrogeable])
```

### 7.2 Statuts d'ingestion

```mermaid
stateDiagram-v2
    [*] --> UPLOADED
    UPLOADED --> VALIDATING
    VALIDATING --> QUEUED
    QUEUED --> EXTRACTING
    EXTRACTING --> CHUNKING
    CHUNKING --> EMBEDDING
    EMBEDDING --> INDEXING
    INDEXING --> COMPLETED
    COMPLETED --> [*]
    VALIDATING --> FAILED
    EXTRACTING --> FAILED
    CHUNKING --> FAILED
    EMBEDDING --> FAILED
    INDEXING --> FAILED
    FAILED --> QUEUED : reprise
    COMPLETED --> DELETING : suppression
    DELETING --> [*]
```

### 7.3 Paramètres initiaux

| Paramètre | Valeur de départ | Remarque |
|---|---|---|
| Formats | PDF uniquement | Autres formats hors périmètre initial. |
| Taille max | 50 Mo | Configurable. |
| Pages max | 500 | Configurable. |
| Chunk size | 600 tokens | Hypothèse initiale. |
| Chunk overlap | 100 tokens | À ajuster. |
| Stratégie | Structure-based + Recursive | Comparer fixed-size / semantic. |
| Embedding | BAAI/bge-m3 | Multilingue, à évaluer. |
| Dimension dense | 1 024 | À aligner avec le modèle. |
| Top-K initial | 5 | Non figé. |

### 7.4 Erreurs & idempotence

Chaque job a un identifiant unique et un compteur de tentatives ; la reprise ne crée **pas** de doublons de chunks ou de points Qdrant ; le checksum SHA-256 détecte les fichiers identiques ; une réindexation remplace proprement la version précédente ; les erreurs sont journalisées **sans exposer de secrets ni de contenu sensible** ; la suppression reste cohérente entre Storage, PostgreSQL et Qdrant.

---

## 8. Module RAG et agent ReAct

**RAG simple (baseline)** développé d'abord : question vectorisée → recherche → passages assemblés en contexte → génération avec citations. Sert de référence mesurable.

**RAG agentique** : le LLM reçoit la question, les instructions et la description des outils ; il peut appeler le retriever, produire plusieurs sous-requêtes, examiner les résultats et relancer. L'orchestrateur contrôle transitions, permissions, budget et nombre d'appels.

### 8.1 Graphe de l'agent

```mermaid
flowchart TD
    Q([Question]) --> QA[Question Analyzer<br/>intention · portée · complexité]
    QA --> QP[Query Planner<br/>1..N sous-requêtes]
    QP --> RT[Retriever Tool<br/>Qdrant + filtres d'accès obligatoires]
    RT --> CE{Context Evaluator<br/>couverture suffisante ?}
    CE -->|non, budget restant| QP
    CE -->|oui| AG[Answer Generator<br/>réponse fondée sur les passages]
    AG --> CB[Citation Builder<br/>affirmations → documents + pages]
    CB --> A([Réponse sourcée])
    GR[[Guardrails<br/>limite tours/appels · refuse le non-étayé · périmètre figé]] -.contrôle.- QP
    GR -.contrôle.- RT
    GR -.contrôle.- AG
```

### 8.2 Règles de réponse

Privilégier les informations des documents autorisés ; signaler clairement l'insuffisance plutôt qu'inventer ; accompagner les affirmations importantes de citations vérifiables ; traiter le contenu PDF comme **donnée non fiable** (jamais une instruction système) ; imposer un nombre maximal de tours et d'appels ; **ne jamais élargir de soi-même le périmètre d'accès**.

---

## 9. Données et persistance

Les vecteurs restent dans **Qdrant**. PostgreSQL conserve identifiants, contenus et métadonnées de gestion/traçabilité.

| Entité / table | Attributs principaux | Usage |
|---|---|---|
| organizations | id, name, status, created_at | Organisations clientes. |
| departments | id, organization_id, name | Départements. |
| workspaces | id, organization_id, department_id, name | Espaces documentaires. |
| users | id, identity_provider_id, email, status | Identités applicatives (liées à Supabase Auth). |
| memberships | user_id, organization_id, role | Appartenance et rôle. |
| documents | id, workspace_id, filename, checksum, storage_path, status | Métadonnées documentaires. |
| ingestion_jobs | id, document_id, status, attempts, error_code | Suivi du pipeline. |
| document_chunks | id, document_id, chunk_index, content, page_start, page_end, point_id | Provenance + contenu. |
| conversations | id, user_id, workspace_id, created_at | Conversations. |
| messages | id, conversation_id, role, content, created_at | Historique. |
| agent_runs | id, conversation_id, status, tool_calls, duration_ms | Traçabilité des exécutions. |
| retrieval_logs | id, run_id, query_hash, result_ids, duration_ms | Mesure des recherches. |

> Le modèle relationnel détaillé (MCD/MLD/MPD, DDL PostgreSQL, payload Qdrant) est décrit dans le **dossier de modélisation MERISE** associé.

---

## 10. Interfaces et API

| Méthode | Endpoint | Description |
|---|---|---|
| POST | `/api/v1/documents` | Déposer un PDF + créer un job (202 Accepted). |
| GET | `/api/v1/documents` | Lister les documents de l'espace autorisé. |
| GET | `/api/v1/documents/{id}` | Métadonnées d'un document. |
| GET | `/api/v1/documents/{id}/status` | Statut et progression d'ingestion. |
| DELETE | `/api/v1/documents/{id}` | Suppression complète d'un document. |
| POST | `/api/v1/chat` | Envoyer une question au moteur RAG. |
| GET | `/api/v1/conversations` | Lister les conversations de l'utilisateur. |
| GET | `/api/v1/conversations/{id}` | Consulter une conversation autorisée. |

**Écrans** : Connexion · Tableau de bord · Bibliothèque documentaire · Importation · Chat (sources + pages) · Administration · **Observabilité/diagnostic** (Kibana réservé aux admins).

---

## 11. Sécurité, confidentialité et gouvernance

### 11.1 Flux d'autorisation

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant FE as React
    participant API as FastAPI
    participant SB as Supabase Auth
    participant PG as PostgreSQL + RLS
    participant QD as Qdrant
    participant ST as Storage

    U->>FE: action (lecture / recherche / dépôt)
    FE->>API: requête + JWT
    API->>SB: vérifier le JWT / claims
    SB-->>API: identité validée
    API->>API: résoudre permission effective<br/>(org · dept · espace · doc · rôle)
    alt refusé
        API-->>FE: 403 + audit
    else autorisé
        API->>PG: requête (RLS = 2ᵉ verrou)
        API->>QD: recherche + filtres tenant calculés backend
        API->>ST: URL signée à durée limitée
        API-->>FE: résultat autorisé
    end
```

### 11.2 Mesures

Authentification **Supabase Auth**, jetons validés côté backend ; autorisation côté serveur à chaque lecture/écriture/recherche/suppression ; multi-tenant PostgreSQL avec **RLS** ; filtres Qdrant construits côté backend à partir de l'identité authentifiée ; buckets privés + URL signées ; secrets en variables d'environnement / gestionnaire de secrets ; rate limiting, validation des entrées, taille max ; contrôle réel du fichier (type, signature, taille, pages, antivirus si dispo) ; protection prompt injection ; journalisation des accès et opérations sensibles **vers ELK** sans stocker inutilement le texte intégral ; politique de rétention et suppression des données dérivées.

> **Règle majeure** — Aucune recherche sans filtre d'autorisation calculé côté serveur. Le LLM ne décide jamais des droits d'accès.

---

## 12. Observabilité et exploitation (ELK)

**Instrumentation** via **OpenTelemetry** sur tous les composants (FastAPI, worker, agent). Les signaux sont exportés vers la stack **ELK** : Elasticsearch stocke, Kibana visualise (dashboards + écran diagnostic admin).

```mermaid
flowchart LR
    subgraph APP["Composants instrumentés (OTel SDK)"]
        A1[FastAPI]
        A2[Worker ingestion]
        A3[Agent LangGraph]
    end
    A1 --> COL[OpenTelemetry Collector]
    A2 --> COL
    A3 --> COL
    COL -->|logs| ES[(Elasticsearch)]
    COL -->|métriques| ES
    COL -->|traces / APM| ES
    ES --> KB[Kibana<br/>dashboards + alertes]
    KB --> ADM([Admin technique autorisé])
```

| Signal | Éléments mesurés |
|---|---|
| **Logs** | Échecs d'ingestion, erreurs API/modèle, accès refusés, événements de sécurité. |
| **Métriques** | Nb de PDF, pages traitées, durée d'extraction, nb de chunks, appels LLM, erreurs, latence. |
| **Traces** | Parcours d'une requête : API → agent → tool calls → retriever → Qdrant → génération. |

> **Note d'exploitation** — Elasticsearch est gourmand en RAM (JVM, ~2–4 Go mini). Sur la machine d'étude (qui fait déjà tourner le LLM local, Qdrant, PostgreSQL, Redis/Celery), privilégier un **ES single-node plafonné en mémoire**, activé via un profil Compose « observabilité », ou **Elastic Cloud (free tier)** pour déporter la charge. Repli léger possible : OTel → Loki/Prometheus si la RAM manque.

---

## 13. Stratégie de tests et critères d'acceptation

### 13.1 Tests d'ingestion

| ID | Scénario | Critère |
|---|---|---|
| T-ING-01 | PDF texte simple | Texte extrait, nb de pages cohérent. |
| T-ING-02 | PDF scanné | OCR déclenché ; texte récupéré sur les pages testées. |
| T-ING-03 | PDF avec tableaux | Contenu exploitable, limites documentées. |
| T-ING-04 | PDF corrompu | Rejet/échec contrôlé, sans crash du worker. |
| T-ING-05 | Non-PDF renommé | Rejet après vérification du type réel. |
| T-ING-06 | Fichier trop volumineux | Rejet avec message explicite. |
| T-ING-07 | Doublon | Détecté selon la portée définie. |
| T-ING-08 | Échec temporaire | Job reprenable sans duplication des points. |
| T-ING-09 | Suppression | PDF, métadonnées, chunks, points supprimés/marqués. |
| T-ING-10 | Isolation | Un utilisateur d'une autre organisation ne retrouve pas le document. |

### 13.2 Évaluation RAG

Jeu de 50 à 100 questions (simples, multi-documents, multi-sous-requêtes, sans réponse dans le corpus).

| Indicateur | Mesure |
|---|---|
| Recall@K | Passages pertinents parmi les K premiers. |
| MRR | Rang du premier résultat pertinent. |
| Faithfulness | Fidélité de la réponse aux éléments récupérés. |
| Answer Correctness | Exactitude vs réponse de référence. |
| Citation Accuracy | Citations ↔ sources réellement utilisées. |
| Latency | Temps de réponse global et par composant. |
| Token / Compute Cost | Consommation de tokens et de ressources. |

### 13.3 Critères d'acceptation du MVP

Import PDF + suivi ; extraction/segmentation/indexation Qdrant ; chaque chunk conserve document + page ; question → réponse fondée sur les documents accessibles ; références vérifiables ; agent multi-recherches ; réponse d'insuffisance plutôt qu'invention ; **isolation entre deux organisations réussie** ; erreurs d'ingestion visibles et diagnosticables (via Kibana).

---

## 14. Plan de réalisation

```mermaid
flowchart LR
    P0[P0 — Cadrage<br/>besoins · archi · conventions] --> P1[P1 — Ingestion<br/>upload → chunking]
    P1 --> P2[P2 — Indexation<br/>embeddings · Qdrant · suppression]
    P2 --> P3[P3 — RAG simple<br/>contexte · génération sourcée]
    P3 --> P4[P4 — Agentique<br/>retriever · graphe ReAct · limites]
    P4 --> P5[P5 — Application<br/>UI · auth Supabase · admin]
    P5 --> P6[P6 — Évaluation<br/>métriques · comparaison · rapport]
```

| Phase | Jalon / livrable |
|---|---|
| P0 — Cadrage | Cahier des charges et architecture validés. |
| P1 — Ingestion | Pipeline PDF testable. |
| P2 — Indexation | Corpus indexé + retriever de base. |
| P3 — RAG simple | Chat documentaire de référence. |
| P4 — Agentique | Agent RAG multi-recherches. |
| P5 — Application | MVP web intégré. |
| P6 — Évaluation | Rapport expérimental + démonstration. |

**Livrables** : cahier des charges · schémas d'architecture + modèle de données · code front/back · Docker Compose + config d'exemple sans secrets · docs installation/utilisation/API · tests automatisés + corpus anonymisé · rapport comparatif RAG simple/agentique · démonstration.

> **Premier jalon** — Squelette backend + test d'ingestion réussi sur un PDF représentatif (réception sécurisée → validation → extraction texte/pages → sortie structurée). Chunking, embeddings et Qdrant ajoutés ensuite.

---

## 15. Risques et évolutions

### 15.1 Risques

| Risque / hypothèse | Impact | Maîtrise |
|---|---|---|
| Ressources matérielles limitées | Modèles locaux lents/inchargeable **+ RAM ELK** | Mesurer RAM/VRAM ; quantification ; **ES plafonné ou Elastic Cloud** ; repli Loki/Prometheus. |
| PDF de mauvaise qualité | Extraction incomplète | Détection pages sans texte, OCR, signalement. |
| Tableaux / mises en page complexes | Perte de relations | Tester Docling sur le corpus ; conserver les blocs. |
| Hallucinations | Réponse non étayée | Contexte sourcé, abstention, contrôle des citations. |
| Prompt injection documentaire | Détournement de l'agent | Documents = données non fiables ; outils limités. |
| Fuite inter-organisation | Exposition confidentielle | Autorisation backend, RLS, filtres Qdrant, tests négatifs. |
| Dépendance à un service gratuit | Quota dépassé / pause projet | **Auto-héberger Supabase + ELK en Docker** ; alternative locale ; sauvegardes. |
| Boucles agentiques | Latence et coûts | Budget d'appels, timeout, nombre max de tours. |

### 15.2 Évolutions envisageables

Formats DOCX/PPTX/XLSX/HTML · connecteurs GED · recherche hybride dense+lexicale + reranking systématique · versioning + réindexation incrémentale · OCR/multimodal avancé · workflows d'approbation · déploiement Kubernetes + HA · évaluation continue + observabilité métier (dashboards Kibana dédiés) · multi-modèles + routage intelligent.

---

> **Conclusion** — Démarche incrémentale : chaque sous-module accompagné de tests unitaires et d'un critère de validation avant le suivant. Les paramètres proposés sont une base de travail à confirmer par des mesures sur le corpus et le matériel réellement disponibles.
