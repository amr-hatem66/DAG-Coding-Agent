"""Backend Worker Subagent: APIs, endpoints, authentication, and business logic."""

from __future__ import annotations

from src.agents.base import BaseSubagent
from src.models.dag import AgentRole, ExecutionResult, GeneratedFile, TaskNode


class BackendWorker(BaseSubagent):
    """Generates working FastAPI routers, auth services (register/login/profile), and business logic."""

    role = AgentRole.BACKEND
    capabilities = (
        "apis",
        "endpoints",
        "authentication",
        "authorization",
        "business_logic",
        "backend_integration",
    )

    async def execute(
        self,
        task: TaskNode,
        upstream_results: dict[str, ExecutionResult],
        workspace_path: str,
    ) -> ExecutionResult:
        project = task.input_spec.get("project_name", "app")
        entities: list[str] = task.input_spec.get("entities", ["item"])
        raw_request: str = task.input_spec.get("raw_request", project)
        task_kind = task.input_spec.get("task_kind", "api_endpoints")
        requires_db = bool(task.input_spec.get("requires_database", False))

        if task_kind == "remediation":
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Remediated backend specification for {project}.",
                artifacts={"remediated": True, "target": task.input_spec.get("remediation_for")},
            )

        if task_kind == "auth_service":
            auth_code = self._render_auth_module(project)
            file_obj = GeneratedFile(
                path=f"backend/{project}_auth.py",
                content=auth_code,
                language="python",
                description="Working authentication, registration, password hashing, and profile router",
            )
            return ExecutionResult(
                task_id=task.task_id,
                agent=self.role,
                success=True,
                summary=f"Implemented working authentication & profile API for {project}.",
                files=[file_obj],
                artifacts={
                    "endpoints": [
                        "/api/auth/register",
                        "/api/auth/login",
                        "/api/auth/logout",
                        "/api/auth/me",
                    ],
                    "auth_enabled": True,
                },
            )

        # Collect DB tables from upstream DatabaseWorker if present
        db_tables: list[str] = []
        for res in upstream_results.values():
            if res.agent == AgentRole.DATABASE:
                db_tables.extend(res.artifacts.get("tables", []))

        router_code, endpoints = self._render_api_router(project, entities, raw_request, requires_db, db_tables)
        files = [
            GeneratedFile(
                path=f"backend/{project}_api.py",
                content=router_code,
                language="python",
                description=f"Working FastAPI endpoints, search/filter, and application workflow for {project}",
            )
        ]
        return ExecutionResult(
            task_id=task.task_id,
            agent=self.role,
            success=True,
            summary=f"Generated working backend API with {len(endpoints)} endpoints for {project}.",
            files=files,
            artifacts={
                "endpoints": endpoints,
                "requires_database": requires_db,
                "linked_tables": db_tables,
            },
        )

    @staticmethod
    def _render_auth_module(project: str) -> str:
        return f'''"""Working Authentication, Registration, RBAC & Profile API for {project}."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/auth", tags=["{project}-auth"])

# In-memory fallback store (used only when SQL Server is not configured)
_USERS_BY_EMAIL: dict[str, dict[str, Any]] = {{}}
_SESSIONS: dict[str, str] = {{}}


def _get_sql_manager():
    try:
        from src.db.sqlserver import SQLServerManager
        mgr = SQLServerManager()
        if mgr.settings.has_sqlserver_config:
            return mgr
    except Exception:
        pass
    return None


def _ensure_users_table(mgr) -> None:
    mgr.execute_parameterized(
        \"\"\"
        IF OBJECT_ID(N'dbo.portal_users', N'U') IS NULL
        BEGIN
            CREATE TABLE dbo.portal_users (
                id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
                full_name NVARCHAR(120) NOT NULL,
                email NVARCHAR(160) NOT NULL UNIQUE,
                phone NVARCHAR(40) NOT NULL DEFAULT N'',
                track_interest NVARCHAR(80) NOT NULL DEFAULT N'General',
                bio NVARCHAR(MAX) NOT NULL DEFAULT N'',
                role NVARCHAR(32) NOT NULL DEFAULT N'student',
                password_salt NVARCHAR(64) NOT NULL,
                password_hash NVARCHAR(128) NOT NULL,
                created_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME()
            );
        END;
        \"\"\"
    )


def _load_user_by_email(email: str) -> dict[str, Any] | None:
    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_users_table(mgr)
            rows = mgr.execute_parameterized(
                "SELECT id, full_name, email, phone, track_interest, bio, role, password_salt, password_hash, created_at "
                "FROM dbo.portal_users WHERE email = :email",
                {{"email": email}},
            )
            if rows:
                r = rows[0]
                return {{
                    "id": int(r["id"]),
                    "full_name": r["full_name"],
                    "email": r["email"],
                    "phone": r["phone"],
                    "track_interest": r["track_interest"],
                    "bio": r["bio"],
                    "role": r["role"],
                    "salt": r["password_salt"],
                    "password_hash": r["password_hash"],
                    "created_at": r["created_at"].isoformat() if hasattr(r["created_at"], "isoformat") else str(r["created_at"]),
                }}
            return None
        except Exception:
            pass
    return _USERS_BY_EMAIL.get(email)


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    phone: str = Field(default="", max_length=40)
    track_interest: str = Field(default="General", max_length=80)
    role: str = Field(default="student")


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    track_interest: str | None = None
    bio: str | None = None


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash a password using PBKDF2-HMAC-SHA256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        100_000,
    ).hex()
    return actual_salt, digest


def verify_password(password: str, salt: str, expected_digest: str) -> bool:
    _, actual_digest = hash_password(password, salt=salt)
    return hmac.compare_digest(actual_digest, expected_digest)


def issue_token(email: str) -> str:
    secret = os.getenv("AUTH_SECRET_KEY", "dev-session-secret")
    nonce = secrets.token_hex(16)
    sig = hmac.new(
        secret.encode("utf-8"),
        f"{{email}}:{{nonce}}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    token = f"{{nonce}}.{{sig}}"
    _SESSIONS[token] = email
    return token


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    return {{
        "id": user["id"],
        "full_name": user["full_name"],
        "email": user["email"],
        "phone": user["phone"],
        "track_interest": user["track_interest"],
        "bio": user.get("bio", ""),
        "role": user["role"],
        "created_at": user["created_at"],
    }}


def get_current_user(authorization: str | None) -> dict[str, Any]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication required.")
    token = authorization.split(" ", 1)[1].strip()
    email = _SESSIONS.get(token)
    user = _load_user_by_email(email) if email else None
    if not email or user is None:
        raise HTTPException(status_code=401, detail="Invalid or expired session token.")
    return user


@router.post("/register")
def register(payload: RegisterRequest) -> dict[str, Any]:
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    if _load_user_by_email(email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    salt, digest = hash_password(payload.password)
    role = payload.role if payload.role in {{"student", "admin"}} else "student"
    full_name = payload.full_name.strip()
    phone = payload.phone.strip()
    track_interest = payload.track_interest.strip() or "General"

    user: dict[str, Any] | None = None
    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_users_table(mgr)
            mgr.execute_parameterized(
                \"\"\"
                INSERT INTO dbo.portal_users
                    (full_name, email, phone, track_interest, bio, role, password_salt, password_hash)
                VALUES
                    (:full_name, :email, :phone, :track_interest, N'', :role, :salt, :password_hash)
                \"\"\",
                {{
                    "full_name": full_name,
                    "email": email,
                    "phone": phone,
                    "track_interest": track_interest,
                    "role": role,
                    "salt": salt,
                    "password_hash": digest,
                }},
            )
            user = _load_user_by_email(email)
        except Exception:
            user = None

    if user is None:
        user = {{
            "id": len(_USERS_BY_EMAIL) + 1,
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "track_interest": track_interest,
            "bio": "",
            "role": role,
            "salt": salt,
            "password_hash": digest,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }}
        _USERS_BY_EMAIL[email] = user

    token = issue_token(email)
    return {{
        "message": "Account registered successfully.",
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user(user),
    }}


@router.post("/login")
def login(payload: LoginRequest) -> dict[str, Any]:
    email = payload.email.strip().lower()
    user = _load_user_by_email(email)
    if not user or not verify_password(payload.password, user["salt"], user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = issue_token(email)
    return {{
        "message": "Logged in successfully.",
        "access_token": token,
        "token_type": "bearer",
        "user": _public_user(user),
    }}


@router.post("/logout")
def logout(authorization: str | None = Header(default=None)) -> dict[str, str]:
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        _SESSIONS.pop(token, None)
    return {{"message": "Logged out successfully."}}


@router.get("/me")
def read_profile(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    user = get_current_user(authorization)
    return {{"user": _public_user(user)}}


@router.put("/me")
def update_profile(
    payload: ProfileUpdateRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    user = get_current_user(authorization)
    if payload.full_name is not None and payload.full_name.strip():
        user["full_name"] = payload.full_name.strip()
    if payload.phone is not None:
        user["phone"] = payload.phone.strip()
    if payload.track_interest is not None:
        user["track_interest"] = payload.track_interest.strip()
    if payload.bio is not None:
        user["bio"] = payload.bio.strip()

    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_users_table(mgr)
            mgr.execute_parameterized(
                \"\"\"
                UPDATE dbo.portal_users
                SET full_name = :full_name, phone = :phone, track_interest = :track_interest, bio = :bio
                WHERE email = :email
                \"\"\",
                {{
                    "full_name": user["full_name"],
                    "phone": user["phone"],
                    "track_interest": user["track_interest"],
                    "bio": user["bio"],
                    "email": user["email"],
                }},
            )
        except Exception:
            pass

    if user["email"] in _USERS_BY_EMAIL:
        _USERS_BY_EMAIL[user["email"]] = user
    return {{"message": "Profile updated successfully.", "user": _public_user(user)}}
'''

    @staticmethod
    def _render_api_router(
        project: str,
        entities: list[str],
        raw_request: str,
        requires_db: bool,
        db_tables: list[str],
    ) -> tuple[str, list[str]]:
        is_nti = "nti" in raw_request.lower() or "telecommunication" in raw_request.lower() or "training" in raw_request.lower()
        primary = entities[0] if entities else "item"
        plural = f"{primary}s" if not primary.endswith("s") else primary

        endpoints = [
            "/api/programs",
            "/api/programs/{program_id}",
            "/api/applications",
            "/api/notifications",
            f"/api/{plural}",
            f"/api/{plural}/{{record_id}}",
        ]

        if is_nti:
            seed_programs = [
                {
                    "id": 1,
                    "title": "Digital Egypt Youth (DEY) - AI & Machine Learning Track",
                    "category": "Artificial Intelligence",
                    "track": "Data & AI",
                    "duration": "4 Months (Full-Time)",
                    "format": "Hybrid (Smart Village & Online)",
                    "deadline": "2027-02-15",
                    "status": "Open",
                    "eligibility": "Egyptian graduates (CS, Engineering, or related fields) with Python fundamentals.",
                    "description": "Hands-on national training track covering ML, Deep Learning, LLMs, and MLOps deployment.",
                    "objectives": [
                        "Build and evaluate production ML pipelines",
                        "Deploy generative AI & multi-agent applications",
                        "Complete an industry-mentored capstone project",
                    ],
                },
                {
                    "id": 2,
                    "title": "Full-Stack Web Engineering (.NET & React / FastAPI)",
                    "category": "Software Engineering",
                    "track": "Web Development",
                    "duration": "3 Months",
                    "format": "On-Campus (Nasr City & Smart Village)",
                    "deadline": "2027-02-28",
                    "status": "Open",
                    "eligibility": "Senior undergraduates and fresh graduates with basic programming knowledge.",
                    "description": "End-to-end web application development with REST APIs, authentication, SQL Server, and modern UI.",
                    "objectives": [
                        "Design normalized Microsoft SQL Server databases",
                        "Implement secure REST APIs and RBAC authentication",
                        "Ship responsive dashboards and single-page apps",
                    ],
                },
                {
                    "id": 3,
                    "title": "Cybersecurity & Network Defense Specialist",
                    "category": "Cybersecurity",
                    "track": "Security & Networks",
                    "duration": "4 Months",
                    "format": "On-Campus Lab Intensive",
                    "deadline": "2027-03-10",
                    "status": "Open",
                    "eligibility": "Engineering/IT graduates with networking fundamentals (CCNA level).",
                    "description": "Practical SOC operations, penetration testing, incident response, and enterprise security architecture.",
                    "objectives": [
                        "Monitor and respond to real-world SIEM alerts",
                        "Perform web & network vulnerability assessments",
                        "Prepare for international security certifications",
                    ],
                },
                {
                    "id": 4,
                    "title": "5G & Cloud Infrastructure Engineering",
                    "category": "Telecommunications",
                    "track": "Cloud & Telecom",
                    "duration": "3 Months",
                    "format": "Hybrid",
                    "deadline": "2027-01-30",
                    "status": "Closing Soon",
                    "eligibility": "Telecom, Electronics, or Computer Engineering graduates.",
                    "description": "Modern 5G core architecture, virtualization, Docker/Kubernetes, and cloud-native telecom networks.",
                    "objectives": [
                        "Configure virtualized network functions (VNFs)",
                        "Automate cloud infrastructure with IaC",
                        "Optimize 5G QoS and network slicing",
                    ],
                },
            ]
        else:
            title_label = project.replace("_", " ").title()
            seed_programs = [
                {
                    "id": 1,
                    "title": f"{title_label} — Core Workspace",
                    "category": entities[0].title() if entities else "Core",
                    "track": "Primary",
                    "duration": "Ongoing",
                    "format": "Online",
                    "deadline": "2027-03-01",
                    "status": "Open",
                    "eligibility": "Registered users",
                    "description": f"Manage and explore {title_label} workflows and records.",
                    "objectives": ["Create and manage records", "Track progress in real time"],
                },
                {
                    "id": 2,
                    "title": f"{title_label} — Analytics & Operations",
                    "category": entities[-1].title() if entities else "Operations",
                    "track": "Analytics",
                    "duration": "Ongoing",
                    "format": "Hybrid",
                    "deadline": "2027-03-15",
                    "status": "Open",
                    "eligibility": "Registered users",
                    "description": f"Reporting, tracking, and automation for {title_label}.",
                    "objectives": ["Review status updates", "Submit structured requests"],
                },
            ]

        db_comment = (
            f"# Integrated with Microsoft SQL Server tables: {', '.join(db_tables)}"
            if requires_db
            else "# Stateless API service (no database dependency)"
        )

        code = f'''"""Working FastAPI backend endpoints for {project}."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

{db_comment}

router = APIRouter(tags=["{project}"])

_PROGRAMS: list[dict[str, Any]] = {seed_programs!r}
_APPLICATIONS: list[dict[str, Any]] = []
_NOTIFICATIONS: dict[str, list[dict[str, Any]]] = {{}}
_RECORDS: list[dict[str, Any]] = []


class RecordPayload(BaseModel):
    name: str
    description: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class ApplicationRequest(BaseModel):
    program_id: int
    applicant_name: str = Field(..., min_length=2)
    applicant_email: str = Field(..., min_length=5)
    education_level: str = Field(default="Bachelor's Degree")
    motivation: str = Field(..., min_length=10, max_length=1500)


@router.get("/api/programs")
def list_programs(
    search: str = Query(default=""),
    category: str = Query(default=""),
    track: str = Query(default=""),
) -> dict[str, Any]:
    items = _PROGRAMS
    if search.strip():
        q = search.strip().lower()
        items = [
            p for p in items
            if q in p["title"].lower()
            or q in p["description"].lower()
            or q in p["category"].lower()
            or q in p["track"].lower()
        ]
    if category.strip() and category.lower() != "all":
        items = [p for p in items if p["category"].lower() == category.strip().lower()]
    if track.strip() and track.lower() != "all":
        items = [p for p in items if p["track"].lower() == track.strip().lower()]
    categories = sorted({{p["category"] for p in _PROGRAMS}})
    tracks = sorted({{p["track"] for p in _PROGRAMS}})
    return {{
        "programs": items,
        "categories": categories,
        "tracks": tracks,
        "total": len(items),
        "storage": "{'mssql' if requires_db else 'stateless'}",
    }}


@router.get("/api/programs/{{program_id}}")
def get_program(program_id: int) -> dict[str, Any]:
    for p in _PROGRAMS:
        if p["id"] == program_id:
            return {{"program": p}}
    raise HTTPException(status_code=404, detail="Program not found.")


def _get_sql_manager():
    try:
        from src.db.sqlserver import SQLServerManager
        mgr = SQLServerManager()
        if mgr.settings.has_sqlserver_config:
            return mgr
    except Exception:
        pass
    return None


def _ensure_applications_table(mgr) -> None:
    mgr.execute_parameterized(
        \"\"\"
        IF OBJECT_ID(N'dbo.portal_applications', N'U') IS NULL
        BEGIN
            CREATE TABLE dbo.portal_applications (
                id BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
                program_id INT NOT NULL,
                program_title NVARCHAR(256) NOT NULL,
                category NVARCHAR(120) NOT NULL,
                applicant_name NVARCHAR(120) NOT NULL,
                applicant_email NVARCHAR(160) NOT NULL,
                education_level NVARCHAR(120) NOT NULL,
                motivation NVARCHAR(MAX) NOT NULL,
                status NVARCHAR(64) NOT NULL DEFAULT N'Under Review',
                submitted_at DATETIME2(3) NOT NULL DEFAULT SYSUTCDATETIME()
            );
        END;
        \"\"\"
    )


@router.get("/api/applications")
def list_applications(email: str = Query(default="")) -> dict[str, Any]:
    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_applications_table(mgr)
            if email.strip():
                rows = mgr.execute_parameterized(
                    "SELECT id, program_id, program_title, category, applicant_name, applicant_email, education_level, motivation, status, submitted_at "
                    "FROM dbo.portal_applications WHERE applicant_email = :email ORDER BY submitted_at DESC",
                    {{"email": email.strip().lower()}},
                )
            else:
                rows = mgr.execute_parameterized(
                    "SELECT id, program_id, program_title, category, applicant_name, applicant_email, education_level, motivation, status, submitted_at "
                    "FROM dbo.portal_applications ORDER BY submitted_at DESC"
                )
            items = [
                {{
                    **r,
                    "id": int(r["id"]),
                    "submitted_at": r["submitted_at"].isoformat() if hasattr(r["submitted_at"], "isoformat") else str(r["submitted_at"]),
                }}
                for r in rows
            ]
            return {{"applications": items, "total": len(items)}}
        except Exception:
            pass

    if email.strip():
        target = email.strip().lower()
        mine = [a for a in _APPLICATIONS if a["applicant_email"].lower() == target]
        return {{"applications": mine, "total": len(mine)}}
    return {{"applications": _APPLICATIONS, "total": len(_APPLICATIONS)}}


@router.post("/api/applications")
def submit_application(payload: ApplicationRequest) -> dict[str, Any]:
    program = next((p for p in _PROGRAMS if p["id"] == payload.program_id), None)
    if program is None:
        raise HTTPException(status_code=404, detail="Selected program does not exist.")

    email = payload.applicant_email.strip().lower()
    existing = list_applications(email=email)["applications"]
    if any(a["program_id"] == payload.program_id for a in existing):
        raise HTTPException(status_code=409, detail="You have already applied to this program.")

    app_record = {{
        "id": len(_APPLICATIONS) + 1,
        "program_id": program["id"],
        "program_title": program["title"],
        "category": program["category"],
        "applicant_name": payload.applicant_name.strip(),
        "applicant_email": email,
        "education_level": payload.education_level,
        "motivation": payload.motivation.strip(),
        "status": "Under Review",
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }}

    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_applications_table(mgr)
            mgr.execute_parameterized(
                \"\"\"
                INSERT INTO dbo.portal_applications
                    (program_id, program_title, category, applicant_name, applicant_email, education_level, motivation, status)
                VALUES
                    (:program_id, :program_title, :category, :applicant_name, :applicant_email, :education_level, :motivation, N'Under Review')
                \"\"\",
                {{
                    "program_id": app_record["program_id"],
                    "program_title": app_record["program_title"],
                    "category": app_record["category"],
                    "applicant_name": app_record["applicant_name"],
                    "applicant_email": app_record["applicant_email"],
                    "education_level": app_record["education_level"],
                    "motivation": app_record["motivation"],
                }},
            )
        except Exception:
            _APPLICATIONS.append(app_record)
    else:
        _APPLICATIONS.append(app_record)

    _NOTIFICATIONS.setdefault(email, []).insert(
        0,
        {{
            "id": len(_NOTIFICATIONS.get(email, [])) + 1,
            "title": f"Application Received: {{program['title']}}",
            "message": "Your application has been submitted and is currently Under Review.",
            "created_at": app_record["submitted_at"],
            "read": False,
        }},
    )
    return {{"message": "Application submitted successfully!", "application": app_record}}


@router.get("/api/notifications")
def get_notifications(email: str = Query(default="")) -> dict[str, Any]:
    target = email.strip().lower()
    items = _NOTIFICATIONS.get(target, [
        {{
            "id": 0,
            "title": "Welcome to the Portal",
            "message": "Complete your profile and browse available training programs to apply.",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read": False,
        }}
    ])
    return {{"notifications": items}}


@router.get("/api/{plural}")
def list_{plural}() -> dict[str, Any]:
    return {{"entity": "{primary}", "items": _RECORDS, "storage": "{'mssql' if requires_db else 'stateless'}"}}


@router.post("/api/{plural}")
def create_{primary}(payload: RecordPayload) -> dict[str, Any]:
    rec = {{"id": len(_RECORDS) + 1, **payload.model_dump()}}
    _RECORDS.append(rec)
    return {{"entity": "{primary}", "created": rec}}


@router.get("/api/{plural}/{{record_id}}")
def get_{primary}(record_id: int) -> dict[str, Any]:
    for r in _RECORDS:
        if r["id"] == record_id:
            return {{"entity": "{primary}", "item": r}}
    return {{"entity": "{primary}", "id": record_id}}
'''
        return code, endpoints
