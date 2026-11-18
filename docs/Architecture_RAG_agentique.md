# Document d'architecture — Système RAG agentique *Enterprise*

> Architecture technique de la plateforme documentaire intelligente (ingestion PDF + agent ReAct).
> Document compagnon du cahier des charges et de la modélisation MERISE.

| Élément | Valeur |
|---|---|
| **Version** | 1.0 (aligné cahier des charges v1.1) |
| **Date** | 18 novembre 2026 |
| **Portée** | Architecture globale, détail par sous-système, pipelines |
| **Stack** | React · FastAPI · Supabase (Auth + Postgres/RLS + Storage) · Qdrant · Redis/Celery · LangGraph · BGE-M3 · OTel → ELK |

**Principes directeurs**
- **FastAPI = point de contrôle unique** : identité, autorisation, validation, orchestration.
- **Isolation multi-tenant** à chaque accès (Postgres RLS + filtres Qdrant calculés backend).
- **Exécution hybride** : IA open source locale/contrôlée, cloud pour stockage et observabilité.
- **Abstraction des fournisseurs** : LLM, embeddings, stockage, vector store remplaçables via interfaces.
- **Le LLM ne décide jamais des droits** ; le contenu PDF est une donnée non fiable.

---

## Sommaire

1. [Architecture globale](#1-architecture-globale)
2. [Architecture en couches](#2-architecture-en-couches)
3. [Architecture détaillée par sous-système](#3-architecture-détaillée-par-sous-système)
4. [Pipelines](#4-pipelines)
5. [Déploiement](#5-déploiement)
6. [Vues transverses](#6-vues-transverses)

---

## 1. Architecture globale

### 1.1 Contexte (niveau système)

```mermaid
flowchart TB
    subgraph ACT["Acteurs"]
        U1([Contributeur])
        U2([Membre / Viewer])
        U3([Administrateur])
        U4([Admin technique])
    end

    SYS["⬢ Plateforme RAG agentique<br/>ingestion PDF · recherche · chat sourcé"]

    subgraph EXT["Services externes / infra"]
        SBX["Supabase<br/>Auth · Postgres · Storage"]
        LLMX["Runtime LLM<br/>Ollama / vLLM"]
        ELKX["ELK<br/>Elasticsearch · Kibana"]
    end

    U1 -->|dépose des PDF| SYS
    U2 -->|pose des questions| SYS
    U3 -->|gère orgs / rôles| SYS
    U4 -->|supervise| SYS
    SYS <--> SBX
    SYS <--> LLMX
    SYS -->|signaux OTel| ELKX
    U4 -->|dashboards| ELKX
```

### 1.2 Conteneurs applicatifs (niveau containers)

```mermaid
flowchart TB
    FE["Frontend SPA<br/>React + TypeScript"]
    API["Backend API<br/>Python + FastAPI"]
    AG["Orchestrateur agent<br/>LangGraph"]
    WK["Worker ingestion<br/>Celery"]
    MQ["Broker<br/>Redis"]

    PG[("PostgreSQL + RLS<br/>Supabase")]
    QD[("Qdrant<br/>vecteurs")]
    ST[("Object Storage<br/>Supabase / S3")]
    AUTH["Supabase Auth"]
    LLM["LLM open source"]
    OT["OTel Collector → ELK"]

    FE -->|HTTPS + JWT| API
    API --> AUTH
    API --> PG
    API --> QD
    API --> ST
    API -->|enqueue| MQ --> WK
    WK --> PG
    WK --> QD
    WK --> ST
    API --> AG --> LLM
    AG -->|Retriever Tool| QD
    API -.-> OT
    WK -.-> OT
    AG -.-> OT
```

> Deux chemins d'exécution partent de l'API : **asynchrone** (ingestion via Redis/Celery) et **interactif** (chat via LangGraph). Les deux convergent sur les mêmes stores (PostgreSQL, Qdrant, Storage) et sont tracés dans ELK.

---

## 2. Architecture en couches

```mermaid
flowchart TB
    L1["① Présentation<br/>React · dashboard · chat · admin · Kibana embarqué"]
    L2["② Application / API<br/>FastAPI · auth applicative · validation · endpoints · orchestration"]
    L3["③ Domaine métier<br/>permissions · ingestion · RAG · agent · citations · guardrails"]
    L4["④ Intégration / abstraction<br/>interfaces LLM · embeddings · stockage · vector store"]
    L5["⑤ Persistance<br/>PostgreSQL+RLS · Qdrant · Object Storage"]
    L6["⑥ Transverse<br/>Supabase Auth · Redis/Celery · OTel → ELK"]

    L1 --> L2 --> L3 --> L4 --> L5
    L6 -.-> L2
    L6 -.-> L3
    L6 -.-> L5
```

| Couche | Responsabilité | Ne fait pas |
|---|---|---|
| ① Présentation | Saisie, affichage des statuts et des réponses sourcées | Ne décide jamais des droits |
| ② Application/API | Point de contrôle : identité, validation, orchestration | N'exécute pas les tâches longues |
| ③ Domaine | Règles métier, permissions effectives, guardrails | Ne parle pas directement aux drivers |
| ④ Intégration | Interfaces remplaçables (LLM/embeddings/storage/vecteurs) | Ne contient pas de logique métier |
| ⑤ Persistance | Stockage relationnel, vectoriel, objet | N'applique pas seule l'autorisation (sauf RLS) |
| ⑥ Transverse | Auth, file d'attente, observabilité | — |

---

## 3. Architecture détaillée par sous-système

### 3.1 API FastAPI — point de contrôle

```mermaid
flowchart LR
    IN([Requête + JWT]) --> MW["Middleware<br/>auth · rate limit · validation"]
    MW --> RT1["Routers<br/>documents · chat · conversations · admin"]
    RT1 --> SVC["Services métier"]
    subgraph SVC["Services métier"]
        S1[PermissionService]
        S2[DocumentService]
        S3[IngestionService]
        S4[ChatService]
    end
    SVC --> PORTS["Ports / interfaces"]
    subgraph PORTS["Ports d'abstraction"]
        P1[LLMProvider]
        P2[EmbeddingProvider]
        P3[StorageProvider]
        P4[VectorStore]
    end
    PORTS --> ADAP["Adapters<br/>Ollama · BGE-M3 · Supabase/S3 · Qdrant"]
```

Le middleware applique l'authentification, le rate limiting et la validation ; les services portent la logique ; les **ports** découplent le domaine des fournisseurs (architecture hexagonale), permettant les comparaisons expérimentales du cahier des charges.

### 3.2 Identité & autorisation

```mermaid
flowchart TB
    subgraph SB["Supabase"]
        A["Auth (GoTrue)<br/>login · OAuth · MFA · JWT"]
        P[("PostgreSQL + RLS<br/>memberships · roles")]
    end
    FE([React]) -->|identifiants| A
    A -->|JWT signé| FE
    FE -->|requête + JWT| API["FastAPI<br/>PermissionService"]
    API -->|vérifie signature + claims| A
    API -->|résout permission effective| P
    API -->|décision appliquée| ENF["Enforcement<br/>Postgres RLS · filtre Qdrant · URL signée"]
```

**Répartition** — Supabase Auth = identité ; PostgreSQL = rôles/adhésions ; RLS = 2ᵉ verrou sur les lignes Postgres ; **FastAPI = décision d'autorisation** sur tous les chemins, Qdrant et Storage inclus (non couverts par le RLS).

> ⚠️ Le RLS n'est actif que si la session DB porte l'identité de l'utilisateur ; une *service role key* le contourne. Propager les claims JWT à la session pour une vraie défense en profondeur.

### 3.3 Persistance (3 stores)

```mermaid
flowchart LR
    API([FastAPI / Worker])
    subgraph STORES["Stores"]
        PG[("PostgreSQL<br/>entités · métadonnées · jobs · convs")]
        QD[("Qdrant<br/>points vectoriels + payload")]
        ST[("Object Storage<br/>PDF originaux")]
    end
    API -->|SQL + RLS| PG
    API -->|upsert / search + filtres| QD
    API -->|put / URL signée| ST
    PG -. qdrant_point_id .-> QD
    PG -. storage_path .-> ST
```

PostgreSQL est la source de vérité métier ; Qdrant ne stocke que vecteurs + payload de provenance ; le Storage garde les PDF. Les liens croisés (`qdrant_point_id`, `storage_path`) assurent la traçabilité et la suppression cohérente.

### 3.4 Ingestion asynchrone

```mermaid
flowchart LR
    API([FastAPI]) -->|job QUEUED| R[(Redis)]
    R --> C["Celery Worker(s)"]
    subgraph C["Celery Worker"]
        E[Docling / PyMuPDF]
        O[Tesseract OCR]
        N[Normalisation]
        K[Chunking]
        EM[BGE-M3 embeddings]
    end
    C -->|upsert| QD[(Qdrant)]
    C -->|statut / chunks| PG[(PostgreSQL)]
    C -->|lecture PDF| ST[(Storage)]
    C -.traces.-> OT[OTel → ELK]
```

Les traitements longs sont déportés hors du cycle requête/réponse ; le worker est **idempotent** (reprise sans doublon) et met à jour le statut du job à chaque étape.

### 3.5 Agent ReAct (LangGraph)

```mermaid
flowchart TD
    IN([Question + contexte autorisé]) --> QA[Question Analyzer]
    QA --> QP[Query Planner]
    QP --> RT[Retriever Tool]
    RT -->|Qdrant + filtres obligatoires| CE{Context Evaluator}
    CE -->|insuffisant + budget| QP
    CE -->|suffisant| AG[Answer Generator]
    AG --> CB[Citation Builder]
    CB --> OUT([Réponse sourcée])
    GR[[Guardrails<br/>max tours/appels · budget · périmètre figé]]
    GR -.-> QP
    GR -.-> RT
    GR -.-> AG
```

L'orchestrateur contrôle les transitions, les permissions, le budget et le nombre d'appels. Le **Retriever Tool** est le seul point d'accès aux données documentaires, et il applique les filtres calculés par le backend.

### 3.6 Observabilité (OTel → ELK)

```mermaid
flowchart LR
    subgraph APP["Instrumentés OTel"]
        A1[FastAPI]
        A2[Worker]
        A3[Agent]
    end
    A1 --> COL[OTel Collector]
    A2 --> COL
    A3 --> COL
    COL -->|logs| ES[(Elasticsearch)]
    COL -->|métriques| ES
    COL -->|traces / APM| ES
    ES --> KB[Kibana]
    KB --> ADM([Admin technique])
```

> ES est gourmand en RAM : en dev, single-node plafonné via un profil Compose « observabilité », ou Elastic Cloud ; repli léger OTel → Loki/Prometheus si nécessaire.

---

## 4. Pipelines

### 4.1 Pipeline d'ingestion PDF

```mermaid
sequenceDiagram
    actor C as Contributeur
    participant FE as React
    participant API as FastAPI
    participant ST as Storage
    participant PG as PostgreSQL
    participant R as Redis
    participant W as Worker
    participant QD as Qdrant

    C->>FE: upload PDF + espace cible
    FE->>API: POST /documents (+JWT)
    API->>API: authz + validation (type, taille, pages)
    API->>API: calcul SHA-256
    API->>ST: stocker le PDF (bucket privé)
    API->>PG: Document + Version + Job (QUEUED)
    API-->>FE: 202 Accepted (id_job)
    API->>R: enqueue job
    R->>W: dispatch
    W->>ST: lire le PDF
    W->>W: extraction → OCR → normalisation → chunking → embeddings
    W->>QD: upsert points + payload tenant
    W->>PG: chunks + statut COMPLETED
    Note over W,QD: idempotent — reprise sans doublon
    FE->>API: GET /documents/{id}/status (polling)
    API-->>FE: COMPLETED
```

### 4.2 Pipeline RAG simple (baseline)

```mermaid
flowchart LR
    Q([Question]) --> AZ[Authz + accès espace]
    AZ --> EMB[Embedding de la requête<br/>BGE-M3]
    EMB --> SR["Recherche Qdrant<br/>top-K + filtres tenant"]
    SR --> CX[Assemblage du contexte]
    CX --> GEN[Génération LLM]
    GEN --> CIT[Citations document + page]
    CIT --> A([Réponse sourcée])
```

### 4.3 Pipeline RAG agentique (boucle ReAct)

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant API as FastAPI
    participant LG as LangGraph
    participant L as LLM
    participant RT as Retriever Tool
    participant QD as Qdrant
    participant PG as PostgreSQL

    U->>API: POST /chat (+JWT)
    API->>API: authz + créer Message + AgentRun
    API->>LG: lancer le graphe
    LG->>L: analyser la question
    loop jusqu'à couverture ou budget épuisé
        L->>LG: planifier sous-requête(s)
        LG->>RT: rechercher
        RT->>QD: query + filtres backend
        QD-->>RT: passages + provenance
        RT-->>LG: chunks autorisés
        LG->>L: évaluer la couverture
    end
    L->>LG: réponse fondée + citations
    LG->>PG: enregistrer réponse + run
    API-->>U: réponse sourcée (streaming possible)
```

### 4.4 Pipeline d'autorisation (transverse)

```mermaid
flowchart TD
    REQ([Requête + JWT]) --> V{JWT valide ?}
    V -->|non| D1([401])
    V -->|oui| PERM[Résoudre org / dept / espace / doc / rôle]
    PERM --> OK{Autorisé ?}
    OK -->|non| D2([403 + audit])
    OK -->|oui| APPLY[Appliquer sur tous les chemins]
    APPLY --> PGx[(Postgres : requête sous RLS)]
    APPLY --> QDx[(Qdrant : filtre tenant backend)]
    APPLY --> STx[(Storage : URL signée)]
```

### 4.5 Pipeline de suppression (saga idempotente)

```mermaid
flowchart TD
    DEL([DELETE /documents/id]) --> A[Authz + marquer DELETING]
    A --> B[Supprimer points Qdrant de toutes les versions]
    B --> C[Supprimer chunks / pages / jobs / versions]
    C --> E[Supprimer objets du Storage]
    E --> F[Marquer DELETED ou supprimer la ligne]
    F --> OK([Terminé])
    B -.échec.-> REC[Job de réconciliation]
    E -.échec.-> REC
    REC -.rejoue.-> B
```

> Pas de transaction distribuée atomique entre PostgreSQL, Qdrant et Storage : état intermédiaire `DELETING`, opérations idempotentes, **job de réconciliation** en filet.

---

## 5. Déploiement

```mermaid
flowchart TB
    subgraph LOCAL["Exécution locale / infra contrôlée"]
        FE[React]
        API[FastAPI]
        AG[LangGraph]
        WK[Celery Worker]
        R[(Redis)]
        QD[(Qdrant)]
        LLM[LLM Ollama/vLLM]
    end
    subgraph CLOUD["Cloud (simplifie l'exploitation)"]
        SB["Supabase<br/>Auth · Postgres · Storage"]
        ELK["ELK / Elastic Cloud"]
    end
    FE --- API --- AG --- LLM
    API --- WK --- R
    WK --- QD
    API --- SB
    API -.-> ELK
    WK -.-> ELK
```

| Service | Emplacement | Justification |
|---|---|---|
| React, FastAPI, LangGraph, LLM | Local / infra contrôlée | Données sensibles ; pas d'envoi à un fournisseur de modèle externe. |
| Redis, Celery, Qdrant | Local | Latence et contrôle ; conteneurs Docker Compose. |
| Supabase (Auth/Postgres/Storage) | Cloud ou auto-hébergé Docker | Identité, RLS, stockage managés ; auto-héberger pour éviter les quotas. |
| ELK | Cloud ou single-node local plafonné | Logs/métriques/traces ; RAM à surveiller. |

**Portabilité** — l'ensemble des services locaux démarre via **Docker Compose** (profils : `core`, `ingestion`, `observability`). Fichier de configuration d'exemple **sans secrets** ; secrets en variables d'environnement.

---

## 6. Vues transverses

### 6.1 Flux de données global

```mermaid
flowchart LR
    PDF([PDF]) --> ST[(Storage)]
    ST --> WK[Worker]
    WK -->|chunks + métadonnées| PG[(PostgreSQL)]
    WK -->|vecteurs + payload| QD[(Qdrant)]
    Q([Question]) --> API[FastAPI]
    API --> QD
    QD -->|passages| API
    API --> PG
    API --> ANS([Réponse + citations])
    PG -. provenance .-> ANS
```

### 6.2 Sécurité (synthèse)

| Contrôle | Mise en œuvre |
|---|---|
| Multi-tenant | RLS Postgres + filtres Qdrant backend + portée org/espace. |
| Authentification | Supabase Auth, JWT validé côté serveur. |
| Autorisation | FastAPI, à chaque lecture/écriture/recherche/suppression. |
| Fichiers | Type réel, signature, taille, pages, antivirus si dispo ; buckets privés + URL signées. |
| Prompt injection | Contenu PDF = donnée non fiable ; jamais une instruction système. |
| Agent | Budget d'appels, timeout, nombre max de tours. |
| Secrets | Variables d'environnement / gestionnaire de secrets ; jamais dans Git/logs. |
| Audit | Acteur, action, ressource, résultat, horodatage → ELK. |

### 6.3 Évolutivité & abstraction

Chaque dépendance lourde est derrière une interface (`LLMProvider`, `EmbeddingProvider`, `StorageProvider`, `VectorStore`) → remplacement d'un fournisseur sans toucher au domaine, et comparaisons expérimentales (modèles, stratégies de chunking, recherche hybride) facilitées. Montée en charge future : workers Celery horizontalement scalables, Qdrant en cluster, déploiement Kubernetes.

---

> **Cohérence documentaire** — Ce document s'appuie sur le **cahier des charges** (exigences, périmètre, décisions) et la **modélisation MERISE** (MCD/MLD/MPD, traitements, données). Les trois forment un ensemble : *besoins → modèle → architecture*.
