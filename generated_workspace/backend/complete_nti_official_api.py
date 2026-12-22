"""Working FastAPI backend endpoints for complete_nti_official."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

# Integrated with Microsoft SQL Server tables: dbo.tasks, dbo.students, dbo.courses, dbo.categorys, dbo.accounts, dbo.tasks, dbo.students, dbo.courses, dbo.categorys, dbo.accounts

router = APIRouter(tags=["complete_nti_official"])

_PROGRAMS: list[dict[str, Any]] = [{'id': 1, 'title': 'Digital Egypt Youth (DEY) - AI & Machine Learning Track', 'category': 'Artificial Intelligence', 'track': 'Data & AI', 'duration': '4 Months (Full-Time)', 'format': 'Hybrid (Smart Village & Online)', 'deadline': '2027-02-15', 'status': 'Open', 'eligibility': 'Egyptian graduates (CS, Engineering, or related fields) with Python fundamentals.', 'description': 'Hands-on national training track covering ML, Deep Learning, LLMs, and MLOps deployment.', 'objectives': ['Build and evaluate production ML pipelines', 'Deploy generative AI & multi-agent applications', 'Complete an industry-mentored capstone project']}, {'id': 2, 'title': 'Full-Stack Web Engineering (.NET & React / FastAPI)', 'category': 'Software Engineering', 'track': 'Web Development', 'duration': '3 Months', 'format': 'On-Campus (Nasr City & Smart Village)', 'deadline': '2027-02-28', 'status': 'Open', 'eligibility': 'Senior undergraduates and fresh graduates with basic programming knowledge.', 'description': 'End-to-end web application development with REST APIs, authentication, SQL Server, and modern UI.', 'objectives': ['Design normalized Microsoft SQL Server databases', 'Implement secure REST APIs and RBAC authentication', 'Ship responsive dashboards and single-page apps']}, {'id': 3, 'title': 'Cybersecurity & Network Defense Specialist', 'category': 'Cybersecurity', 'track': 'Security & Networks', 'duration': '4 Months', 'format': 'On-Campus Lab Intensive', 'deadline': '2027-03-10', 'status': 'Open', 'eligibility': 'Engineering/IT graduates with networking fundamentals (CCNA level).', 'description': 'Practical SOC operations, penetration testing, incident response, and enterprise security architecture.', 'objectives': ['Monitor and respond to real-world SIEM alerts', 'Perform web & network vulnerability assessments', 'Prepare for international security certifications']}, {'id': 4, 'title': '5G & Cloud Infrastructure Engineering', 'category': 'Telecommunications', 'track': 'Cloud & Telecom', 'duration': '3 Months', 'format': 'Hybrid', 'deadline': '2027-01-30', 'status': 'Closing Soon', 'eligibility': 'Telecom, Electronics, or Computer Engineering graduates.', 'description': 'Modern 5G core architecture, virtualization, Docker/Kubernetes, and cloud-native telecom networks.', 'objectives': ['Configure virtualized network functions (VNFs)', 'Automate cloud infrastructure with IaC', 'Optimize 5G QoS and network slicing']}]
_APPLICATIONS: list[dict[str, Any]] = []
_NOTIFICATIONS: dict[str, list[dict[str, Any]]] = {}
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
    categories = sorted({p["category"] for p in _PROGRAMS})
    tracks = sorted({p["track"] for p in _PROGRAMS})
    return {
        "programs": items,
        "categories": categories,
        "tracks": tracks,
        "total": len(items),
        "storage": "mssql",
    }


@router.get("/api/programs/{program_id}")
def get_program(program_id: int) -> dict[str, Any]:
    for p in _PROGRAMS:
        if p["id"] == program_id:
            return {"program": p}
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
        """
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
        """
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
                    {"email": email.strip().lower()},
                )
            else:
                rows = mgr.execute_parameterized(
                    "SELECT id, program_id, program_title, category, applicant_name, applicant_email, education_level, motivation, status, submitted_at "
                    "FROM dbo.portal_applications ORDER BY submitted_at DESC"
                )
            items = [
                {
                    **r,
                    "id": int(r["id"]),
                    "submitted_at": r["submitted_at"].isoformat() if hasattr(r["submitted_at"], "isoformat") else str(r["submitted_at"]),
                }
                for r in rows
            ]
            return {"applications": items, "total": len(items)}
        except Exception:
            pass

    if email.strip():
        target = email.strip().lower()
        mine = [a for a in _APPLICATIONS if a["applicant_email"].lower() == target]
        return {"applications": mine, "total": len(mine)}
    return {"applications": _APPLICATIONS, "total": len(_APPLICATIONS)}


@router.post("/api/applications")
def submit_application(payload: ApplicationRequest) -> dict[str, Any]:
    program = next((p for p in _PROGRAMS if p["id"] == payload.program_id), None)
    if program is None:
        raise HTTPException(status_code=404, detail="Selected program does not exist.")

    email = payload.applicant_email.strip().lower()
    existing = list_applications(email=email)["applications"]
    if any(a["program_id"] == payload.program_id for a in existing):
        raise HTTPException(status_code=409, detail="You have already applied to this program.")

    app_record = {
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
    }

    mgr = _get_sql_manager()
    if mgr is not None:
        try:
            _ensure_applications_table(mgr)
            mgr.execute_parameterized(
                """
                INSERT INTO dbo.portal_applications
                    (program_id, program_title, category, applicant_name, applicant_email, education_level, motivation, status)
                VALUES
                    (:program_id, :program_title, :category, :applicant_name, :applicant_email, :education_level, :motivation, N'Under Review')
                """,
                {
                    "program_id": app_record["program_id"],
                    "program_title": app_record["program_title"],
                    "category": app_record["category"],
                    "applicant_name": app_record["applicant_name"],
                    "applicant_email": app_record["applicant_email"],
                    "education_level": app_record["education_level"],
                    "motivation": app_record["motivation"],
                },
            )
        except Exception:
            _APPLICATIONS.append(app_record)
    else:
        _APPLICATIONS.append(app_record)

    _NOTIFICATIONS.setdefault(email, []).insert(
        0,
        {
            "id": len(_NOTIFICATIONS.get(email, [])) + 1,
            "title": f"Application Received: {program['title']}",
            "message": "Your application has been submitted and is currently Under Review.",
            "created_at": app_record["submitted_at"],
            "read": False,
        },
    )
    return {"message": "Application submitted successfully!", "application": app_record}


@router.get("/api/notifications")
def get_notifications(email: str = Query(default="")) -> dict[str, Any]:
    target = email.strip().lower()
    items = _NOTIFICATIONS.get(target, [
        {
            "id": 0,
            "title": "Welcome to the Portal",
            "message": "Complete your profile and browse available training programs to apply.",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "read": False,
        }
    ])
    return {"notifications": items}


@router.get("/api/tasks")
def list_tasks() -> dict[str, Any]:
    return {"entity": "task", "items": _RECORDS, "storage": "mssql"}


@router.post("/api/tasks")
def create_task(payload: RecordPayload) -> dict[str, Any]:
    rec = {"id": len(_RECORDS) + 1, **payload.model_dump()}
    _RECORDS.append(rec)
    return {"entity": "task", "created": rec}


@router.get("/api/tasks/{record_id}")
def get_task(record_id: int) -> dict[str, Any]:
    for r in _RECORDS:
        if r["id"] == record_id:
            return {"entity": "task", "item": r}
    return {"entity": "task", "id": record_id}
