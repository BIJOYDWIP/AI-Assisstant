"""
Execution API - Day 3 Architecture
===================================
Implements baseline + task script separation with surgical self-healing.

Day 3 Features:
- Selector-only healing (no new actions, no order changes)
- Max 3 healing attempts per task
- Confidence gate (< 0.7 = don't apply)
- Full healing audit log
- Baseline remains IMMUTABLE

Healing triggers ONLY on:
- Selector not found / timeout
- DOM hash mismatch + selector failure

NO healing on:
- Network errors
- Page load failures
- Assertion failures
- Invalid input
"""

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import datetime
from bson import ObjectId
import json
import asyncio

from app.core.database import db
from app.services.ai_service import gemini_service, AIResponseValidationError
from app.services.playwright_service import playwright_executor
from app.services.action_executor import ActionExecutor, ActionExecutionError
from app.services.baseline_service import baseline_service
from app.services.task_script_service import task_script_service
from app.services.dom_service import dom_service
from app.services.healing_service import healing_service
from app.models.actions import (
    ActionPlan, Action, ActionType, ExecutionMode, get_execution_mode, get_block_reason,
    CONFIDENCE_THRESHOLD_BLOCK, CONFIDENCE_THRESHOLD_DRY_RUN
)
from app.models.scripts import (
    BaselineStatus, TaskScriptStatus, DOMChangeStatus
)
from app.models.healing import (
    FailureType, classify_failure, is_healable_failure,
    HEALING_MAX_ATTEMPTS, HEALING_MIN_CONFIDENCE
)
from app.models import ExecutionStatus

router = APIRouter(prefix="/execute", tags=["execution"])


# =============================================================================
# REQUEST/RESPONSE MODELS
# =============================================================================

class TaskExecuteRequest(BaseModel):
    website_id: str
    task: str
    inputs: Optional[Dict[str, str]] = None
    force_execute: bool = False
    enable_healing: bool = True  # Day 3: Enable self-healing


class ExecuteResponse(BaseModel):
    execution_id: str
    website_id: str
    baseline_script_id: str
    task_script_id: str
    execution_mode: str
    confidence: float
    message: str
    block_reason: Optional[str] = None
    dom_changed: bool = False
    healing_enabled: bool = True


class HealingStatusResponse(BaseModel):
    execution_id: str
    healing_attempted: bool
    healing_succeeded: bool
    attempts_made: int
    max_attempts: int
    selectors_fixed: int
    healing_history: List[Dict[str, Any]]


class DryRunPreview(BaseModel):
    execution_mode: str = "dry_run"
    confidence: float
    block_reason: str
    baseline_script_id: str
    task_script_id: str
    actions_planned: int
    action_previews: List[Dict[str, Any]]
    page_screenshot: Optional[str] = None
    highlighted_elements: int = 0
    dom_changed: bool = False
    recommendations: List[str]


# =============================================================================
# ACTIVE WEBSOCKET CONNECTIONS
# =============================================================================

active_connections: Dict[str, WebSocket] = {}


# =============================================================================
# MAIN EXECUTION ENDPOINT
# =============================================================================

@router.post("/task")
async def execute_task(request: TaskExecuteRequest):
    """
    Execute a task with baseline/task script architecture and self-healing.
    
    Flow:
    1. Get or create baseline (one per website, immutable)
    2. Get or create task script (references baseline)
    3. Check DOM changes
    4. Apply confidence gating
    5. Execute: baseline → task actions
    6. On selector failure: attempt healing (max 3 attempts)
    """
    
    websites_collection = db.get_collection("websites")
    executions_collection = db.get_collection("executions")
    
    # Get website
    try:
        website = await websites_collection.find_one({"_id": ObjectId(request.website_id)})
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid website ID")
    
    if not website:
        raise HTTPException(status_code=404, detail="Website not found")
    
    if website.get("crawl_status") != "complete":
        raise HTTPException(status_code=400, detail="Website analysis not complete")
    
    website_id = str(website["_id"])
    
    # Step 1: Get or create baseline
    try:
        baseline = await baseline_service.get_or_create_baseline(website_id, website)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get/create baseline: {str(e)}")
    
    baseline_id = baseline.get("_id") or baseline.get("id")
    
    # Step 2: Get or create task script
    try:
        task_script = await task_script_service.get_or_create_task_script(
            website_id=website_id,
            baseline_id=baseline_id,
            task_description=request.task,
            website=website,
            baseline=baseline
        )
    except AIResponseValidationError as e:
        raise HTTPException(status_code=422, detail=f"AI validation failed: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to create task script: {str(e)}")
    
    task_script_id = task_script.get("_id") or task_script.get("id")
    
    # Step 3: Check DOM changes
    dom_changed = baseline.get("dom_change_detected", False)
    if baseline.get("status") == BaselineStatus.STALE.value:
        dom_changed = True
    
    # Step 4: Confidence gating
    confidence = task_script.get("confidence", 0.0)
    mode = get_execution_mode(confidence)
    
    if mode == ExecutionMode.BLOCKED:
        return await handle_blocked_execution(
            website=website,
            baseline=baseline,
            task_script=task_script,
            task=request.task,
            dom_changed=dom_changed,
            executions_collection=executions_collection
        )
    
    if mode == ExecutionMode.DRY_RUN and not request.force_execute:
        return await handle_dry_run_execution(
            website=website,
            baseline=baseline,
            task_script=task_script,
            task=request.task,
            inputs=request.inputs or {},
            dom_changed=dom_changed,
            executions_collection=executions_collection
        )
    
    # Step 5: Full execution with healing
    return await handle_full_execution(
        website=website,
        baseline=baseline,
        task_script=task_script,
        task=request.task,
        inputs=request.inputs or {},
        dom_changed=dom_changed,
        enable_healing=request.enable_healing,
        executions_collection=executions_collection
    )


# =============================================================================
# EXECUTION MODE HANDLERS
# =============================================================================

async def handle_blocked_execution(
    website: Dict,
    baseline: Dict,
    task_script: Dict,
    task: str,
    dom_changed: bool,
    executions_collection
) -> Dict[str, Any]:
    """Handle blocked execution."""
    
    confidence = task_script.get("confidence", 0.0)
    reason = get_block_reason(confidence, ExecutionMode.BLOCKED)
    
    execution_data = {
        "website_id": str(website["_id"]),
        "baseline_script_id": baseline.get("_id") or baseline.get("id"),
        "task_script_id": task_script.get("_id") or task_script.get("id"),
        "task_description": task,
        "status": "blocked",
        "execution_mode": ExecutionMode.BLOCKED.value,
        "confidence": confidence,
        "block_reason": reason,
        "dom_changed": dom_changed,
        "healing_enabled": False,
        "started_at": datetime.utcnow(),
        "completed_at": datetime.utcnow(),
    }
    
    result = await executions_collection.insert_one(execution_data)
    
    raise HTTPException(
        status_code=403,
        detail={
            "execution_id": str(result.inserted_id),
            "execution_mode": "blocked",
            "confidence": confidence,
            "threshold": CONFIDENCE_THRESHOLD_BLOCK,
            "block_reason": reason,
        }
    )


async def handle_dry_run_execution(
    website: Dict,
    baseline: Dict,
    task_script: Dict,
    task: str,
    inputs: Dict[str, str],
    dom_changed: bool,
    executions_collection
) -> DryRunPreview:
    """Handle dry-run with visual feedback."""
    
    confidence = task_script.get("confidence", 0.0)
    reason = get_block_reason(confidence, ExecutionMode.DRY_RUN)
    baseline_id = baseline.get("_id") or baseline.get("id")
    task_script_id = task_script.get("_id") or task_script.get("id")
    
    execution_data = {
        "website_id": str(website["_id"]),
        "baseline_script_id": baseline_id,
        "task_script_id": task_script_id,
        "task_description": task,
        "status": "dry_run",
        "execution_mode": ExecutionMode.DRY_RUN.value,
        "confidence": confidence,
        "block_reason": reason,
        "dom_changed": dom_changed,
        "started_at": datetime.utcnow(),
    }
    
    result = await executions_collection.insert_one(execution_data)
    execution_id = str(result.inserted_id)
    
    context = await playwright_executor.create_context()
    page = await context.new_page()
    
    try:
        for nav_action in baseline.get("navigation_actions", []):
            if nav_action.get("type") == "goto":
                await page.goto(nav_action.get("value"), timeout=nav_action.get("timeout_ms", 30000))
            elif nav_action.get("type") == "wait_for_navigation":
                await page.wait_for_load_state('networkidle', timeout=nav_action.get("timeout_ms", 10000))
        
        executor = ActionExecutor(page)
        task_actions = task_script.get("actions", [])
        action_plan = ActionPlan(
            confidence=confidence,
            reasoning=task_script.get("reasoning", ""),
            actions=[Action(**a) for a in task_actions],
            warnings=task_script.get("warnings", []),
            schema_version="1.0.0"
        )
        
        dry_run_result = await executor.execute_plan(action_plan, inputs)
        
        action_previews = []
        for action in task_actions:
            preview = {
                "id": action.get("id"),
                "type": action.get("type"),
                "selector": action.get("selector"),
                "intended_action": action.get("description") or f"{action.get('type')} on {action.get('selector')}",
            }
            action_previews.append(preview)
        
        await executions_collection.update_one(
            {"_id": ObjectId(execution_id)},
            {"$set": {"completed_at": datetime.utcnow()}}
        )
        
        recommendations = [
            f"Confidence is {confidence:.2f}, threshold is {CONFIDENCE_THRESHOLD_DRY_RUN}",
            "Set force_execute=true to execute (use with caution)",
        ]
        if dom_changed:
            recommendations.insert(0, "⚠️ DOM has changed - self-healing will be attempted on execution")
        
        return DryRunPreview(
            execution_mode="dry_run",
            confidence=confidence,
            block_reason=reason,
            baseline_script_id=baseline_id,
            task_script_id=task_script_id,
            actions_planned=len(task_actions),
            action_previews=action_previews,
            page_screenshot=dry_run_result.get("page_screenshot") if isinstance(dry_run_result, dict) else getattr(dry_run_result, 'page_screenshot', None),
            highlighted_elements=dry_run_result.get("highlighted_elements", 0) if isinstance(dry_run_result, dict) else getattr(dry_run_result, 'highlighted_elements', 0),
            dom_changed=dom_changed,
            recommendations=recommendations
        )
    finally:
        await context.close()


async def handle_full_execution(
    website: Dict,
    baseline: Dict,
    task_script: Dict,
    task: str,
    inputs: Dict[str, str],
    dom_changed: bool,
    enable_healing: bool,
    executions_collection
) -> ExecuteResponse:
    """Handle full execution with self-healing."""
    
    confidence = task_script.get("confidence", 0.0)
    baseline_id = baseline.get("_id") or baseline.get("id")
    task_script_id = task_script.get("_id") or task_script.get("id")
    
    execution_data = {
        "website_id": str(website["_id"]),
        "baseline_script_id": baseline_id,
        "task_script_id": task_script_id,
        "task_description": task,
        "status": ExecutionStatus.RUNNING.value,
        "execution_mode": ExecutionMode.EXECUTE.value,
        "confidence": confidence,
        "dom_changed": dom_changed,
        "healing_enabled": enable_healing,
        "healing_attempts": 0,
        "healing_succeeded": False,
        "started_at": datetime.utcnow(),
        "inputs": {k: "***" for k in inputs.keys()},
    }
    
    result = await executions_collection.insert_one(execution_data)
    execution_id = str(result.inserted_id)
    
    asyncio.create_task(run_execution_with_healing(
        execution_id=execution_id,
        website=website,
        baseline=baseline,
        task_script=task_script,
        inputs=inputs,
        dom_changed=dom_changed,
        enable_healing=enable_healing
    ))
    
    message = f"Execution started with {len(task_script.get('actions', []))} actions."
    if enable_healing:
        message += " Self-healing enabled (max 3 attempts)."
    if dom_changed:
        message += " ⚠️ DOM change detected."
    
    return ExecuteResponse(
        execution_id=execution_id,
        website_id=str(website["_id"]),
        baseline_script_id=baseline_id,
        task_script_id=task_script_id,
        execution_mode=ExecutionMode.EXECUTE.value,
        confidence=confidence,
        message=message,
        dom_changed=dom_changed,
        healing_enabled=enable_healing
    )


# =============================================================================
# BACKGROUND EXECUTION WITH HEALING
# =============================================================================

async def run_execution_with_healing(
    execution_id: str,
    website: Dict,
    baseline: Dict,
    task_script: Dict,
    inputs: Dict[str, str],
    dom_changed: bool,
    enable_healing: bool
):
    """
    Execute with self-healing support.
    
    On selector failure:
    1. Classify failure (healable vs non-healable)
    2. If healable, attempt repair (max 3 times)
    3. If confidence < 0.7, don't apply fix
    4. Log all attempts
    """
    
    executions_collection = db.get_collection("executions")
    
    async def send_ws_update(data: Dict):
        if execution_id in active_connections:
            try:
                await active_connections[execution_id].send_json(data)
            except:
                pass
    
    context = await playwright_executor.create_context()
    page = await context.new_page()
    
    healing_attempts = 0
    healing_succeeded = False
    
    try:
        # =================================
        # PHASE 1: Baseline execution
        # =================================
        await send_ws_update({
            "type": "status",
            "phase": "baseline",
            "message": "Executing baseline"
        })
        
        for nav_action in baseline.get("navigation_actions", []):
            if nav_action.get("type") == "goto":
                await page.goto(nav_action.get("value"), timeout=nav_action.get("timeout_ms", 30000))
            elif nav_action.get("type") == "wait_for_navigation":
                await page.wait_for_load_state('networkidle', timeout=nav_action.get("timeout_ms", 10000))
        
        for check in baseline.get("page_ready_checks", []):
            try:
                if check.get("type") == "selector_exists":
                    await page.wait_for_selector(check.get("value"), timeout=check.get("timeout_ms", 10000))
                elif check.get("type") == "network_idle":
                    await page.wait_for_load_state('networkidle', timeout=check.get("timeout_ms", 10000))
            except:
                pass
        
        for popup in baseline.get("popup_handlers", []):
            try:
                locator = page.locator(popup.get("selector"))
                if await locator.count() > 0 and await locator.first.is_visible():
                    await locator.first.click(timeout=popup.get("timeout_ms", 2000))
            except:
                pass
        
        # Get current DOM state
        current_html = await page.content()
        current_dom_hash = dom_service.generate_dom_hash(current_html)
        baseline_dom_hash = baseline.get("dom_hash", "")
        
        if current_dom_hash != baseline_dom_hash:
            dom_changed = True
            await send_ws_update({
                "type": "warning",
                "message": "DOM has changed from baseline"
            })
        
        await executions_collection.update_one(
            {"_id": ObjectId(execution_id)},
            {"$set": {
                "baseline_executed": True,
                "dom_hash_at_execution": current_dom_hash,
                "dom_changed": dom_changed
            }}
        )
        
        # =================================
        # PHASE 2: Task execution with healing
        # =================================
        await send_ws_update({
            "type": "status",
            "phase": "task",
            "message": "Executing task actions"
        })
        
        # Get fresh task script (may have been healed in previous run)
        fresh_task_script = await task_script_service.get_task_script_by_id(
            task_script.get("_id") or task_script.get("id")
        )
        if fresh_task_script:
            task_script = fresh_task_script
        
        task_actions = task_script.get("actions", [])
        action_plan = ActionPlan(
            confidence=task_script.get("confidence", 0.0),
            reasoning=task_script.get("reasoning", ""),
            actions=[Action(**a) for a in task_actions],
            warnings=task_script.get("warnings", []),
            schema_version="1.0.0"
        )
        
        executor = ActionExecutor(page, screenshot_callback=send_ws_update)
        result = await executor.execute_plan(action_plan, inputs)
        
        # Check if we need healing
        if not result.get("success") and enable_healing:
            failed_action = result.get("failed_action")
            
            if failed_action:
                error_message = failed_action.get("error", "")
                failure_type = classify_failure(error_message)
                
                # Only heal selector failures
                if is_healable_failure(failure_type):
                    await send_ws_update({
                        "type": "healing",
                        "status": "starting",
                        "failure_type": failure_type.value,
                        "failing_selector": failed_action.get("selector")
                    })
                    
                    # Attempt healing
                    healed, new_selector, healing_result = await healing_service.attempt_healing(
                        execution_id=execution_id,
                        task_script=task_script,
                        failing_action=failed_action,
                        error_message=error_message,
                        current_html=current_html,
                        current_dom_hash=current_dom_hash,
                        baseline_dom_hash=baseline_dom_hash
                    )
                    
                    healing_attempts = healing_result.total_attempts
                    
                    if healed and new_selector:
                        healing_succeeded = True
                        
                        # Apply the fix to task script
                        await healing_service.apply_selector_fix(
                            task_script_id=task_script.get("_id") or task_script.get("id"),
                            action_id=failed_action.get("id"),
                            old_selector=failed_action.get("selector"),
                            new_selector=new_selector
                        )
                        
                        await send_ws_update({
                            "type": "healing",
                            "status": "applied",
                            "old_selector": failed_action.get("selector"),
                            "new_selector": new_selector,
                            "confidence": healing_result.attempts[-1].repair_confidence if healing_result.attempts else 0
                        })
                        
                        # Re-execute with fixed selector
                        await send_ws_update({
                            "type": "status",
                            "phase": "retry",
                            "message": "Re-executing with healed selector"
                        })
                        
                        # Refresh task script and re-execute
                        fresh_task_script = await task_script_service.get_task_script_by_id(
                            task_script.get("_id") or task_script.get("id")
                        )
                        if fresh_task_script:
                            task_actions = fresh_task_script.get("actions", [])
                            action_plan = ActionPlan(
                                confidence=fresh_task_script.get("confidence", 0.0),
                                reasoning=fresh_task_script.get("reasoning", ""),
                                actions=[Action(**a) for a in task_actions],
                                warnings=fresh_task_script.get("warnings", []),
                                schema_version="1.0.0"
                            )
                            
                            result = await executor.execute_plan(action_plan, inputs)
                    else:
                        await send_ws_update({
                            "type": "healing",
                            "status": "failed",
                            "reason": healing_result.attempts[-1].rejection_reason if healing_result.attempts else "Unknown"
                        })
                else:
                    await send_ws_update({
                        "type": "healing",
                        "status": "skipped",
                        "reason": f"Non-healable failure type: {failure_type.value}"
                    })
        
        # Final result
        success = result.get("success", False)
        status = ExecutionStatus.SUCCESS.value if success else ExecutionStatus.FAILED.value
        
        await executions_collection.update_one(
            {"_id": ObjectId(execution_id)},
            {"$set": {
                "status": status,
                "completed_at": datetime.utcnow(),
                "task_executed": True,
                "result": result,
                "execution_log": executor.execution_log,
                "healing_attempts": healing_attempts,
                "healing_succeeded": healing_succeeded,
            }}
        )
        
        await task_script_service.update_execution_stats(
            task_script.get("_id") or task_script.get("id"),
            success=success
        )
        
        await send_ws_update({
            "type": "complete",
            "status": status,
            "success": success,
            "healing_attempted": healing_attempts > 0,
            "healing_succeeded": healing_succeeded,
        })
        
    except Exception as e:
        error_str = str(e)
        failure_type = classify_failure(error_str)
        
        await executions_collection.update_one(
            {"_id": ObjectId(execution_id)},
            {"$set": {
                "status": ExecutionStatus.FAILED.value,
                "completed_at": datetime.utcnow(),
                "error_message": error_str,
                "failure_type": failure_type.value,
                "healing_attempts": healing_attempts,
                "healing_succeeded": healing_succeeded,
            }}
        )
        
        await task_script_service.update_execution_stats(
            task_script.get("_id") or task_script.get("id"),
            success=False
        )
        
        await send_ws_update({
            "type": "error",
            "error": error_str,
            "failure_type": failure_type.value,
            "healable": is_healable_failure(failure_type),
        })
        
    finally:
        await context.close()


# =============================================================================
# HEALING ENDPOINTS
# =============================================================================

@router.get("/healing/{execution_id}")
async def get_healing_status(execution_id: str):
    """Get healing status for an execution."""
    
    executions_collection = db.get_collection("executions")
    
    try:
        execution = await executions_collection.find_one({"_id": ObjectId(execution_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid execution ID")
    
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")
    
    task_script_id = execution.get("task_script_id")
    healing_history = await healing_service.get_healing_history(task_script_id)
    
    return HealingStatusResponse(
        execution_id=execution_id,
        healing_attempted=execution.get("healing_attempts", 0) > 0,
        healing_succeeded=execution.get("healing_succeeded", False),
        attempts_made=execution.get("healing_attempts", 0),
        max_attempts=HEALING_MAX_ATTEMPTS,
        selectors_fixed=len([h for h in healing_history if h.get("healed")]),
        healing_history=healing_history
    )


@router.get("/healing/history/{task_script_id}")
async def get_task_healing_history(task_script_id: str):
    """Get full healing history for a task script."""
    
    history = await healing_service.get_healing_history(task_script_id)
    
    return {
        "task_script_id": task_script_id,
        "total_healing_sessions": len(history),
        "history": history
    }


# =============================================================================
# GET ENDPOINTS
# =============================================================================

@router.get("/{execution_id}")
async def get_execution(execution_id: str):
    """Get execution details."""
    
    executions_collection = db.get_collection("executions")
    
    try:
        execution = await executions_collection.find_one({"_id": ObjectId(execution_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid execution ID")
    
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found")
    
    execution["_id"] = str(execution["_id"])
    return execution


@router.get("/history/{website_id}")
async def get_execution_history(website_id: str, limit: int = 20):
    """Get execution history."""
    
    executions_collection = db.get_collection("executions")
    
    executions = await executions_collection.find(
        {"website_id": website_id}
    ).sort("started_at", -1).limit(limit).to_list(length=limit)
    
    for execution in executions:
        execution["_id"] = str(execution["_id"])
    
    return {"executions": executions, "count": len(executions)}


@router.get("/baseline/{website_id}")
async def get_website_baseline(website_id: str):
    """Get baseline for a website."""
    
    baseline = await baseline_service.get_baseline(website_id)
    
    if not baseline:
        raise HTTPException(status_code=404, detail="No baseline found")
    
    return baseline


@router.get("/scripts/{website_id}")
async def get_website_task_scripts(website_id: str, include_deprecated: bool = False):
    """Get task scripts for a website."""
    
    scripts = await task_script_service.get_task_scripts_for_website(
        website_id, 
        include_deprecated=include_deprecated
    )
    
    return {"scripts": scripts, "count": len(scripts)}


@router.delete("/scripts/{script_id}")
async def delete_task_script(script_id: str):
    """Delete a task script (baseline unaffected)."""
    
    success = await task_script_service.delete_task_script(script_id)
    
    if not success:
        raise HTTPException(status_code=404, detail="Task script not found")
    
    return {"message": "Task script deleted", "baseline_affected": False}


# =============================================================================
# WEBSOCKET
# =============================================================================

@router.websocket("/ws/{execution_id}")
async def websocket_endpoint(websocket: WebSocket, execution_id: str):
    """WebSocket for live updates."""
    
    await websocket.accept()
    active_connections[execution_id] = websocket
    
    try:
        executions_collection = db.get_collection("executions")
        execution = await executions_collection.find_one({"_id": ObjectId(execution_id)})
        
        if execution:
            await websocket.send_json({
                "type": "status",
                "execution_mode": execution.get("execution_mode"),
                "confidence": execution.get("confidence"),
                "status": execution.get("status"),
                "healing_enabled": execution.get("healing_enabled", True),
            })
        
        while True:
            try:
                data = await asyncio.wait_for(websocket.receive_text(), timeout=30)
                if data == "ping":
                    await websocket.send_text("pong")
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "keepalive"})
            
    except WebSocketDisconnect:
        pass
    finally:
        if execution_id in active_connections:
            del active_connections[execution_id]


# =============================================================================
# INFO ENDPOINTS
# =============================================================================

@router.get("/confidence/thresholds")
async def get_confidence_thresholds():
    """Get confidence thresholds."""
    
    return {
        "thresholds": {
            "block": CONFIDENCE_THRESHOLD_BLOCK,
            "dry_run": CONFIDENCE_THRESHOLD_DRY_RUN,
            "healing_min": HEALING_MIN_CONFIDENCE,
        },
        "healing": {
            "max_attempts": HEALING_MAX_ATTEMPTS,
            "min_confidence_to_apply": HEALING_MIN_CONFIDENCE,
        }
    }
