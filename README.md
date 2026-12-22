# Dynamic DAG-Based Multi-Agent Coding System

A working, modular **Dynamic DAG Coding Agent** powered by **LangGraph** (multi-agent orchestration, shared state, messaging, and recovery), **NetworkX** (dynamic DAG construction, cycle detection, dependency validation, and topological sorting), a **custom async parallel DAG Scheduler**, and **Microsoft SQL Server** (`SQLAlchemy` + `pyodbc`).

---

## Architecture Overview

![System Architecture](docs/architecture.png)

```mermaid
flowchart TD
    User["User Request"] --> LG["LangGraph Orchestrator (StateGraph + MemorySaver)"]
    LG --> Planner["Planner Agent (Analyze, Inspect Repo, Decompose)"]
    Planner --> NX["NetworkX DAG Builder & Validator (Strictly Acyclic)"]
    NX --> UI["Display DAG Before Execution (Web UI / CLI)"]
    UI --> Sched["Custom Async Parallel DAG Scheduler"]

    subgraph Subagents["Four Specialized Subagents (Dynamically Assigned)"]
        FE["FrontendWorker"]
        BE["BackendWorker"]
        DB["DatabaseWorker (Microsoft SQL Server)"]
        QA["QAWorker"]
    end

    Sched --> FE
    Sched --> BE
    Sched --> DB
    Sched --> QA

    Sched -->|"Task Failed"| Rec["Recovery Controller"]
    Rec -->|"FailureReport -> Replan"| Planner
    Planner -->|"Generate New Acyclic DAG V2+"| NX

    Sched -->|"All Tasks Completed"| Int["Integration / Merge Component (Non-Agent)"]
    Int --> Summary["QA Verification & Final Execution Summary"]
```

### Separation of Responsibilities

| Component | Technology / Role | Responsibilities |
| :--- | :--- | :--- |
| **Orchestrator** | `LangGraph` (`StateGraph` + `MemorySaver`) | Multi-agent control flow, shared state, inter-agent `agent_messages`, checkpointing, and recovery routing. |
| **Planner Agent** | `src/agents/planner.py` | Analyzes requests, inspects existing workspace, dynamically decomposes tasks, assigns subagents, and replans **DAG V2+** on failure. Does not implement code itself. |
| **DAG Engine** | `NetworkX` (`nx.DiGraph`) | Builds directed task graphs, rejects cycles (`nx.is_directed_acyclic_graph`, `nx.find_cycle`), validates dependencies, and computes topological generations (`nx.topological_generations`). |
| **Parallel Executor** | Custom `DAGScheduler` (`asyncio`) | Discovers ready tasks, runs independent tasks concurrently, enforces dependency order, passes upstream outputs downstream, and marks failed/blocked tasks. |
| **Subagents (4)** | `FrontendWorker`, `BackendWorker`, `DatabaseWorker`, `QAWorker` | Domain-specific code, SQL Server schema/stored procedures, and test generation. Only required subagents are included in each DAG. |
| **Integration Component** | Plain deterministic component (NOT an agent) | Collects worker artifacts, safely resolves file conflicts, preserves existing working files (`.bak` backups), and verifies cross-layer compatibility. |
| **Recovery Controller** | `src/engine/recovery.py` | Captures error context, classifies root cause, triggers Planner replanning into a new acyclic DAG version (**never** adds backward edges). |
| **Database Layer** | **Microsoft SQL Server** (`SQLAlchemy` + `pyodbc`) | Environment-configured SQL Server persistence, transactional operations, parameterized queries, and version-controlled T-SQL migrations. |

---

## Execution Workflow

```mermaid
flowchart LR
    A["User Request"] --> B["Planner Analysis & Repo Inspection"]
    B --> C["Dynamic Task Decomposition"]
    C --> D["NetworkX DAG Build & Validation"]
    D --> E["Display DAG to User (Before Execution)"]
    E --> F["Automatic Parallel DAG Execution"]
    F -->|"Failure"| G["Recovery Controller -> Planner DAG V2"]
    G --> E
    F -->|"Success"| H["Integration / Merge Component"]
    H --> I["QA Verification & Final Report"]
```

---

## Project Structure

```text
.
├── .env.example                    # Microsoft SQL Server & runtime environment template
├── requirements.txt                # Python dependencies (FastAPI, LangGraph, NetworkX, SQLAlchemy, pyodbc)
├── migrations/
│   ├── 001_initial_schema.sql      # SQL Server tables, constraints, and indexes
│   └── 002_stored_procedures.sql   # Transactional T-SQL stored procedures
├── src/
│   ├── config.py                   # Pydantic Settings (env-var only; no hardcoded credentials)
│   ├── cli.py                      # Rich terminal CLI runner
│   ├── models/
│   │   ├── dag.py                  # TaskNode, DAGEdge, DAGPlan, ExecutionResult, FailureReport, MergeReport
│   │   └── state.py                # ExecutionState, RecoveryAttempt, ExecutionEvent, RunStatus
│   ├── dag/
│   │   ├── validator.py            # NetworkX cycle detection, dependency checks, topological sort
│   │   ├── builder.py              # Dynamic DAGBuilder + NetworkX DiGraph export
│   │   └── visualizer.py           # Mermaid, ASCII, and SVG layered layout generator
│   ├── db/
│   │   ├── sqlserver.py            # SQLAlchemy + pyodbc SQL Server manager & error handling
│   │   ├── orm_models.py           # SQLAlchemy 2.0 ORM models for dbo.* tables
│   │   ├── migrations.py           # Version-controlled SQL Server migration runner
│   │   └── repository.py           # Persistence repository for runs, DAGs, tasks, recovery logs
│   ├── agents/
│   │   ├── inspector.py            # Existing workspace/codebase inspector
│   │   ├── base.py                 # BaseSubagent interface
│   │   ├── planner.py              # PlannerAgent (dynamic decomposition + DAG V2 replanning)
│   │   ├── frontend_worker.py      # FrontendWorker Subagent
│   │   ├── backend_worker.py       # BackendWorker Subagent
│   │   ├── database_worker.py      # DatabaseWorker Subagent (Microsoft SQL Server)
│   │   └── qa_worker.py            # QAWorker Subagent
│   ├── engine/
│   │   ├── state_manager.py        # Live state & WebSocket event pub/sub
│   │   ├── scheduler.py            # Custom async parallel DAGScheduler
│   │   ├── integrator.py           # Non-agent Integration / Merge Component
│   │   ├── recovery.py             # RecoveryController
│   │   └── orchestrator.py         # LangGraph StateGraph Orchestrator
│   ├── api/
│   │   └── app.py                  # FastAPI REST + WebSocket backend
│   └── ui/
│       ├── index.html              # Interactive Dynamic DAG Dashboard
│       ├── styles.css
│       └── app.js                  # Live SVG DAG renderer, V1/V2 switcher, task inspector
└── tests/
    └── test_dag_system.py          # Automated test suite for all 9+ scenarios
```

---

## Microsoft SQL Server Configuration

1. Install **Microsoft ODBC Driver 18 for SQL Server** (or 17) on your machine.
2. Copy `.env.example` to `.env` and populate your SQL Server credentials (never commit `.env` or hardcode credentials):

```env
MSSQL_SERVER=localhost
MSSQL_PORT=1433
MSSQL_DATABASE=DagCodingAgentDB
MSSQL_USER=sa
MSSQL_PASSWORD=YourStrong!Passw0rd
MSSQL_DRIVER=ODBC Driver 18 for SQL Server
MSSQL_TRUSTED_CONNECTION=false
MSSQL_ENCRYPT=yes
MSSQL_TRUST_SERVER_CERTIFICATE=yes
```

3. Apply version-controlled SQL Server migrations via API (`POST /api/db/migrate`) or Python:

```bash
python -c "from src.db import SQLServerManager, SQLServerMigrationRunner; print(SQLServerMigrationRunner(SQLServerManager()).apply_all())"
```

---

## Running the System

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Start the Interactive Web UI, API & Generated Website Preview

Run the FastAPI server with `--reload-dir src` (so generated files in `generated_workspace/` don't restart the server):

```bash
uvicorn src.api.app:app --host 127.0.0.1 --port 8000 --reload --reload-dir src
```

Then open **`http://127.0.0.1:8000`** in your browser to:
- Enter any software development request (or pick a preset) and click **Plan & Execute DAG**.
- Inspect the **dynamically generated DAG before execution starts**.
- Watch independent tasks execute in parallel with live status updates (`Pending` → `Ready` → `Running` → `Completed` / `Failed` / `Blocked`).
- Toggle **Demo Recovery (V1 → V2)** to watch `RecoveryController` trigger `PlannerAgent` to generate a new acyclic **DAG V2**.
- Click the green **`Open Generated Website (Live Preview) ↗`** button in the **Integration & Final Report** panel (or visit `http://127.0.0.1:8000/preview/frontend/<project_name>.html`) to open the generated website live with working registration, login, dashboard, and SQL Server persistence (`dbo.portal_users` and `dbo.portal_applications`).

### 3. Run via CLI

```bash
python -m src.cli "Build a full-stack inventory dashboard with product REST API and Microsoft SQL Server database"
```

To demo automatic recovery and DAG V2 replanning from the CLI:

```bash
python -m src.cli "Build a stateless task manager REST API without database" --fail-task T_BE_API
```

### 4. Run the Automated Test Suite

```bash
python -m unittest discover -s tests -v
```

### Covered Test Scenarios

1. Single-subagent request (Frontend only) + DAG displayed before execution.
2. Multi-subagent full-stack request (all 4 subagents + LangGraph checkpointed messaging).
3. Independent tasks executing in true parallel (verified via wall-clock timestamp overlap).
4. Sequential dependency ordering (verified via completion/start timestamps + NetworkX DAG).
5. Invalid cyclic DAG rejected with exact cycle path via NetworkX.
6. Task failure triggering `RecoveryController` → `PlannerAgent` → acyclic **DAG V2** execution.
7. Request requiring no database changes (`DatabaseWorker` omitted, no `.sql` files generated).
8. Request requiring Microsoft SQL Server schema, relationships, indexes, stored procedures, and `SQLAlchemy + pyodbc`.
9. SQL Server missing config & unreachable host error handling with credential redaction.
10. Different user requests dynamically generating different DAG structures.
11. FastAPI REST API + `IntegrationComponent` safe preservation of existing workspace files.

---

## Team Members

- Amr Hatem
- Abdelrahman Mahmoud
- Omar Emara
