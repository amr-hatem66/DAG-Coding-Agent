"""FastAPI application serving REST endpoints, WebSocket live execution stream, and DAG UI."""

from __future__ import annotations

import asyncio
import importlib.util
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import get_settings
from src.dag.visualizer import DAGVisualizer
from src.db.migrations import SQLServerMigrationRunner
from src.db.sqlserver import SQLServerError
from src.engine.orchestrator import DAGOrchestrator
from src.models.state import ExecutionEvent


UI_DIR = Path(__file__).resolve().parent.parent / "ui"


class RunRequestPayload(BaseModel):
    user_request: str = Field(..., min_length=3, description="Software development request")
    workspace_path: str | None = Field(default=None, description="Optional target workspace path")
    simulate_failure_task: str | None = Field(
        default=None,
        description="Optional task_id (e.g. T_BE_API) to fail on DAG v1 to demonstrate Recovery -> DAG V2",
    )
    simulated_delay_sec: float = Field(default=0.25, ge=0.0, le=5.0)
    run_sync: bool = Field(default=False, description="If true, wait until execution completes before responding")


def create_app(orchestrator: DAGOrchestrator | None = None) -> FastAPI:
    app = FastAPI(
        title="Dynamic DAG-Based Multi-Agent Coding System",
        version="1.0.0",
        description="Planner + 4 Subagents (Frontend, Backend, SQL Server Database, QA) with Dynamic DAG, Parallel Scheduler, Integrator, and Recovery Controller.",
    )
    orch = orchestrator or DAGOrchestrator(settings=get_settings())
    app.state.orchestrator = orch
    background_tasks: set[asyncio.Task[Any]] = set()

    if UI_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(UI_DIR)), name="static")

    # Dynamic live sub-app for generated backend routers (auth, programs, applications)
    generated_api_app = FastAPI(title="Generated Workspace API")
    app.mount("/generated-api", generated_api_app)

    def _reload_generated_backend(workspace_dir: str | Path) -> list[str]:
        """Load generated FastAPI routers from workspace/backend/*.py into /generated-api."""
        ws_root = Path(workspace_dir).resolve()
        backend_dir = ws_root / "backend"
        if not backend_dir.exists():
            return []

        # Keep only FastAPI internal routes (openapi/docs) and replace generated ones
        generated_api_app.router.routes = [
            r for r in generated_api_app.router.routes
            if getattr(r, "path", "") in {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
        ]
        loaded: list[str] = []
        for py_file in sorted(backend_dir.glob("*.py")):
            spec = importlib.util.spec_from_file_location(f"gen_{py_file.stem}_{uuid.uuid4().hex[:6]}", py_file)
            if spec is None or spec.loader is None:
                continue
            mod = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(mod)
                router = getattr(mod, "router", None)
                if router is not None:
                    generated_api_app.include_router(router)
                    loaded.append(py_file.name)
            except Exception:
                continue
        return loaded

    # Auto-load any previously generated backend on server startup
    _reload_generated_backend(orch.settings.target_workspace)

    @app.get("/", include_in_schema=False)
    async def serve_ui() -> FileResponse:
        return FileResponse(UI_DIR / "index.html")

    @app.get("/preview/{file_path:path}", include_in_schema=False)
    async def serve_generated_preview(file_path: str) -> FileResponse:
        ws_root = Path(orch.settings.target_workspace).resolve()
        target = (ws_root / file_path).resolve()
        if ws_root not in target.parents or not target.is_file():
            raise HTTPException(status_code=404, detail=f"Preview file '{file_path}' not found.")
        return FileResponse(target)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "sqlserver": orch.db_manager.settings.safe_sqlserver_summary(),
            "agents": [r.value for r in orch.workers.keys()],
        }

    @app.get("/api/db/status")
    async def db_status() -> dict[str, Any]:
        return orch.db_manager.test_connection()

    @app.post("/api/db/migrate")
    async def run_db_migrations() -> dict[str, Any]:
        runner = SQLServerMigrationRunner(orch.db_manager)
        try:
            return runner.apply_all(ensure_db=True)
        except SQLServerError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/runs")
    async def start_run(payload: RunRequestPayload) -> dict[str, Any]:
        run_id = f"run-{uuid.uuid4().hex[:10]}"
        options: dict[str, Any] = {
            "simulated_delay_sec": payload.simulated_delay_sec,
            "pre_execution_pause_sec": 0.35 if not payload.run_sync else 0.0,
        }
        if payload.simulate_failure_task:
            options["inject_failures"] = {
                payload.simulate_failure_task: {
                    "error_type": "SpecificationMismatchError",
                    "message": f"Injected failure on {payload.simulate_failure_task} to verify Recovery -> DAG V2",
                    "recoverable": True,
                }
            }

        if payload.run_sync:
            state = await orch.run(
                user_request=payload.user_request,
                workspace_path=payload.workspace_path,
                run_id=run_id,
                options=options,
            )
            _reload_generated_backend(state.workspace_path)
            return _serialize_run(state)

        # Launch asynchronously so client can connect to WebSocket & see DAG before execution
        async def _run_and_mount() -> None:
            state = await orch.run(
                user_request=payload.user_request,
                workspace_path=payload.workspace_path,
                run_id=run_id,
                options=options,
            )
            _reload_generated_backend(state.workspace_path)

        task = asyncio.create_task(_run_and_mount())
        background_tasks.add(task)
        task.add_done_callback(background_tasks.discard)
        # Brief yield so state & DAG V1 are registered immediately
        await asyncio.sleep(0.05)
        state = orch.state_manager.get_run(run_id)
        return _serialize_run(state) if state else {"run_id": run_id, "status": "Planning"}

    @app.get("/api/runs")
    async def list_runs() -> list[dict[str, Any]]:
        return [
            {
                "run_id": s.run_id,
                "user_request": s.user_request,
                "status": s.status.value,
                "current_dag_version": s.current_dag_version,
                "created_at": s.created_at.isoformat(),
            }
            for s in orch.state_manager.list_runs()
        ]

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict[str, Any]:
        state = orch.state_manager.get_run(run_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found.")
        return _serialize_run(state)

    @app.websocket("/ws/runs/{run_id}")
    async def stream_run(websocket: WebSocket, run_id: str) -> None:
        await websocket.accept()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        async def _listener(event: ExecutionEvent) -> None:
            await queue.put(event.model_dump(mode="json"))

        orch.state_manager.subscribe(run_id, _listener)
        try:
            # Send current snapshot immediately if run already exists
            existing = orch.state_manager.get_run(run_id)
            if existing is not None:
                await websocket.send_json({"event_type": "snapshot", "state": _serialize_run(existing)})

            while True:
                event_data = await queue.get()
                await websocket.send_json(event_data)
                if event_data.get("event_type") == "run_completed":
                    latest = orch.state_manager.get_run(run_id)
                    if latest is not None:
                        await websocket.send_json({"event_type": "snapshot", "state": _serialize_run(latest)})
        except WebSocketDisconnect:
            pass
        finally:
            orch.state_manager.unsubscribe(run_id, _listener)

    return app


def _serialize_run(state: Any) -> dict[str, Any]:
    data = state.model_dump(mode="json")
    data["dag_layouts"] = [DAGVisualizer.to_ui_layout(dag) for dag in state.dag_versions]
    return data


app = create_app()
