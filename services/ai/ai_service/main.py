"""ai-service: turns a natural-language timetable request into a short, validated list of actions (NVIDIA NIM).
The model only plans; the web app executes every action through the normal, permission-checked REST APIs."""
from fastapi import Body, Depends, HTTPException

from tt_common.app import create_service_app
from tt_common.db import make_engine
from tt_common.security import Principal, require

from . import ai

engine = make_engine("ai")
app = create_service_app("ai", "Timetable Platform - AI Service", engine)


@app.get("/status", tags=["ai"])
def status(_: Principal = Depends(require("admin", "coordinator"))):
    return {"configured": ai.configured(), "model": ai.MODEL}


@app.post("/plan", tags=["ai"])
def plan(body: dict = Body(...), _: Principal = Depends(require("admin", "coordinator"))):
    """Body: {prompt, state:{cfg,DEPS,SECS,F,S}} -> {say, actions[], tokens}."""
    prompt = str(body.get("prompt", "")).strip()[:600]
    if not prompt:
        raise HTTPException(400, "Type a request first")
    if not ai.configured():
        raise HTTPException(503, "AI is not configured: add NVIDIA_API_KEY to the .env file (run setup.bat) and restart")
    try:
        return ai.plan(prompt, body.get("state", {}))
    except ValueError as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        raise HTTPException(502, f"AI service error: {str(e)[:160]}")
