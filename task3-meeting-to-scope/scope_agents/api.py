from __future__ import annotations
import os
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .models import Draft
from .workflow import ApprovalError, Workflow


class ProjectIn(BaseModel):
    name: str = Field(min_length=1)


class MeetingIn(BaseModel):
    label: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    meeting_date: str
    text: str = Field(min_length=10)


class ApproveIn(BaseModel):
    reviewer: str


def create_app(wf: Workflow | None = None) -> FastAPI:
    wf = wf or Workflow(os.environ.get("SCOPE_DB", "scope.sqlite3"))
    app = FastAPI(title="Meeting to Scope", version="1.0.0")

    @app.post("/projects", status_code=201)
    def mk(body: ProjectIn):
        return {"id": wf.create_project(body.name)}

    @app.post("/projects/{pid}/meetings", status_code=201)
    def meeting(pid: int, body: MeetingIn):
        try:
            return {"version_id": wf.process_meeting(pid, body.label, body.meeting_date, body.text)}
        except KeyError:
            raise HTTPException(404, "no such project")
        except ApprovalError as e:
            raise HTTPException(409, str(e))
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.get("/versions/{vid}")
    def get(vid: int):
        try:
            v = wf.version(vid)
        except KeyError:
            raise HTTPException(404, "no such version")
        return {"id": v["id"], "project_id": v["project_id"], "n": v["n"], "status": v["status"], "approved_by": v["approved_by"], "draft": Draft.model_validate_json(v["payload"]).model_dump()}

    @app.get("/projects/{pid}/versions")
    def versions(pid: int):
        return [{"id": r["id"], "n": r["n"], "status": r["status"]} for r in wf.db.execute("SELECT id,n,status FROM versions WHERE project_id=? ORDER BY n", (pid,))]

    @app.post("/versions/{vid}/approve")
    def approve(vid: int, body: ApproveIn):
        try:
            wf.approve(vid, body.reviewer)
        except KeyError:
            raise HTTPException(404, "no such version")
        except ApprovalError as e:
            raise HTTPException(422, str(e))
        return {"status": "approved"}

    @app.post("/versions/{vid}/send")
    def send(vid: int):
        try:
            return {"sent": True, "proposal_md": wf.send(vid)}
        except KeyError:
            raise HTTPException(404, "no such version")
        except ApprovalError as e:
            raise HTTPException(409, str(e))

    @app.get("/audit/{pid}")
    def audit(pid: int):
        return [dict(r) for r in wf.db.execute("SELECT * FROM audit WHERE project_id=? ORDER BY id", (pid,))]

    @app.get("/health")
    def health():
        return {"status": "ok", "llm": "claude" if wf.llm.available else "offline-heuristic", "knowledge_brain": wf.kb.base}

    @app.get("/")
    def ui():
        return FileResponse("static/index.html")

    return app
