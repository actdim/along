"""Run supervision control and live SSE progress streaming API endpoints."""

from pathlib import Path
from typing import Any, List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from alongkit import daemon, orchestration_profiles, service_config
from ..core.collector import EntityCollector
from ..core.watcher import tail_run_events_sse
from ..schemas.runs import (
    CreateRunRequest,
    PipelinesListResponse,
    ResumeRunRequest,
    RunSummarySchema,
)
from .auth_api import require_authenticated_operator, require_csrf_and_origin
from .entities_api import get_collector

router = APIRouter(prefix="/runs", tags=["Runs"])


def _get_supervisor_or_503(request: Request) -> daemon.RunnerDaemon:
    service_mode = bool(getattr(request.app.state, "service_mode", False))
    supervisor = getattr(request.app.state, "supervisor", None)
    if not service_mode or supervisor is None:
        raise HTTPException(
            status_code=503,
            detail="Run supervisor is only active under 'along serve' / 'along daemon --web'",
        )
    return supervisor


@router.get(
    "/pipelines",
    response_model=PipelinesListResponse,
    summary="List available built-in and repository pipeline templates",
    dependencies=[Depends(require_authenticated_operator)],
)
def list_pipeline_templates(
    collector: EntityCollector = Depends(get_collector),
) -> PipelinesListResponse:
    names = orchestration_profiles.list_pipeline_names(str(collector.repo_root))
    return PipelinesListResponse(pipelines=names)


@router.get(
    "",
    response_model=List[RunSummarySchema],
    summary="List queued, running, paused, and historical runs",
    dependencies=[Depends(require_authenticated_operator)],
)
def list_supervisor_runs(
    request: Request,
    status: Optional[str] = Query(None, description="Optional run status filter"),
    limit: Optional[int] = Query(None, ge=1, le=200, description="Maximum number of runs to return"),
    collector: EntityCollector = Depends(get_collector),
) -> List[RunSummarySchema]:
    supervisor = getattr(request.app.state, "supervisor", None)
    if supervisor is not None:
        raw_runs = supervisor.list_runs(status=status, limit=limit)
    else:
        raw_runs = daemon.list_run_records(str(collector.repo_root), status=status, limit=limit)
    return [RunSummarySchema.model_validate(r) for r in raw_runs]


@router.get(
    "/{run_id}",
    response_model=RunSummarySchema,
    summary="Get run status and stage summary by run_id",
    dependencies=[Depends(require_authenticated_operator)],
)
def get_supervisor_run(
    run_id: str,
    request: Request,
    collector: EntityCollector = Depends(get_collector),
) -> RunSummarySchema:
    supervisor = getattr(request.app.state, "supervisor", None)
    if supervisor is not None:
        rec = supervisor.get_run(run_id)
    else:
        rec = daemon.load_run_record(str(collector.repo_root), run_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
    return RunSummarySchema.model_validate(rec)


@router.post(
    "",
    response_model=RunSummarySchema,
    summary="Enqueue an issue or pipeline run in the unified service supervisor",
)
def create_supervisor_run(
    body: CreateRunRequest,
    request: Request,
    sess: Any = Depends(require_csrf_and_origin),
) -> RunSummarySchema:
    supervisor = _get_supervisor_or_503(request)
    overrides = {}
    if body.runtime:
        overrides["runtime"] = body.runtime
    if body.model:
        overrides["model"] = body.model
    if body.effort:
        overrides["effort"] = body.effort
    if body.timeout is not None:
        overrides["timeout"] = body.timeout

    try:
        rec = supervisor.enqueue_run(
            kind=body.kind,
            slug=body.slug,
            pipeline=body.pipeline,
            set_vars=body.set_vars or None,
            overrides=overrides or None,
            from_stage=body.from_stage,
            dry_run=body.dry_run,
            worktree_mode=body.worktree,
            chat_id=body.chat_id,
            requested_by=sess.user_id,
            dispatch_now=True,
        )
    except service_config.RuntimeNotConfiguredError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except daemon.RunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return RunSummarySchema.model_validate(rec)


@router.post(
    "/{run_id}/stop",
    response_model=RunSummarySchema,
    summary="Cancel a queued run or terminate a running worker subprocess tree",
)
def stop_supervisor_run(
    run_id: str,
    request: Request,
    _sess: Any = Depends(require_csrf_and_origin),
) -> RunSummarySchema:
    supervisor = _get_supervisor_or_503(request)
    try:
        rec = supervisor.stop_run(run_id)
    except daemon.RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except service_config.RuntimeNotConfiguredError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except daemon.RunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RunSummarySchema.model_validate(rec)


@router.post(
    "/{run_id}/resume",
    response_model=RunSummarySchema,
    summary="Resume a paused needs-input run without repeating completed stages",
)
def resume_supervisor_run(
    run_id: str,
    request: Request,
    body: Optional[ResumeRunRequest] = None,
    _sess: Any = Depends(require_csrf_and_origin),
) -> RunSummarySchema:
    supervisor = _get_supervisor_or_503(request)
    req_body = body or ResumeRunRequest()
    try:
        rec = supervisor.resume_run(
            run_id,
            from_stage=req_body.from_stage,
            answer=req_body.answer,
            set_vars=req_body.set_vars or None,
            dispatch_now=True,
        )
    except daemon.RunNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except service_config.RuntimeNotConfiguredError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except daemon.RunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RunSummarySchema.model_validate(rec)


@router.get(
    "/{run_id}/events",
    summary="Stream live orchestrator stage progress events for a run via Server-Sent Events (SSE)",
    dependencies=[Depends(require_authenticated_operator)],
)
async def stream_supervisor_run_events(
    run_id: str,
    request: Request,
    collector: EntityCollector = Depends(get_collector),
    last_event_id: Optional[str] = Header(None, alias="Last-Event-ID"),
) -> StreamingResponse:
    resume_id: Optional[int] = None
    if last_event_id is not None and last_event_id.strip():
        try:
            resume_id = int(last_event_id.strip())
        except ValueError:
            raise HTTPException(status_code=400, detail="Last-Event-ID must be an integer") from None
        if resume_id < -1:
            raise HTTPException(status_code=400, detail="Last-Event-ID must be >= -1")
    supervisor = getattr(request.app.state, "supervisor", None)
    if supervisor is not None:
        rec = supervisor.get_run(run_id)
        repo_root_str = supervisor.repo_root
    else:
        repo_root_str = str(collector.repo_root)
        rec = daemon.load_run_record(repo_root_str, run_id)

    if rec is None:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")

    events_file = Path(rec.get("events_file") or daemon.get_run_events_path(repo_root_str, run_id))
    record_file = Path(daemon.get_run_record_path(repo_root_str, run_id))

    return StreamingResponse(
        tail_run_events_sse(
            events_file=events_file,
            record_file=record_file,
            is_disconnected=request.is_disconnected,
            last_event_id=resume_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
