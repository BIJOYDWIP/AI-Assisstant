"""
Control Panel API
=================
Endpoint for the 5-input control panel UI.

Maps user-friendly inputs to the existing safe execution engine.
All safety rules from Day 1-3 are preserved and ADDITIVE.
"""

from fastapi import APIRouter, HTTPException, BackgroundTasks
from typing import Dict, Any, List
from datetime import datetime
from bson import ObjectId
import asyncio
import uuid

from app.core.database import db
from app.services.input_normalizer import input_normalizer
from app.services.permission_service import permission_service, PermissionDeniedError
from app.services.baseline_service import baseline_service
from app.services.task_script_service import task_script_service
from app.services.ai_service import gemini_service
from app.models.control_panel import (
    AccessLevel, DepthLevel, 
    ControlPanelRequest, ControlPanelResponse,
    NormalizedWebsite
)

router = APIRouter(prefix="/control", tags=["control-panel"])


# =============================================================================
# MAIN CONTROL PANEL ENDPOINT
# =============================================================================

@router.post("/execute", response_model=ControlPanelResponse)
async def execute_from_control_panel(
    request: ControlPanelRequest,
    background_tasks: BackgroundTasks
):
    """
    Execute tasks from the 5-input control panel.
    
    SAFETY GUARANTEES:
    - Permission layer is ADDITIVE (never weakens existing safety)
    - Level 3 = NO execution, only script generation
    - Each website gets isolated baseline
    - All existing Day 1-3 safety preserved
    """
    
    request_id = str(uuid.uuid4())
    
    # =========================================================================
    # STEP 1: Normalize website inputs
    # =========================================================================
    
    normalized_websites = input_normalizer.normalize_websites(request.websites)
    valid_websites = [w for w in normalized_websites if w.is_valid]
    invalid_websites = [w for w in normalized_websites if not w.is_valid]
    
    if not valid_websites:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "No valid websites provided",
                "invalid_inputs": [w.original_input for w in invalid_websites],
                "errors": [w.error for w in invalid_websites if w.error]
            }
        )
    
    # =========================================================================
    # STEP 2: Check execution permission
    # =========================================================================
    
    access_level = request.access_level
    execution_allowed = permission_service.check_execution_allowed(access_level)
    
    if not execution_allowed:
        # Level 3: CODE_GEN_ONLY - generate scripts but don't execute
        return await handle_code_gen_only(
            request_id=request_id,
            websites=valid_websites,
            task_description=request.task_description,
            future_processes=request.future_processes,
            depth_level=request.depth_level
        )
    
    # =========================================================================
    # STEP 3: Process each website (isolated baselines)
    # =========================================================================
    
    website_results = []
    warnings = []
    
    for website in valid_websites:
        try:
            result = await process_single_website(
                website=website,
                task_description=request.task_description,
                depth_level=request.depth_level,
                access_level=access_level,
                background_tasks=background_tasks
            )
            website_results.append(result)
        except PermissionDeniedError as e:
            website_results.append({
                "website": website.normalized_url,
                "domain": website.domain,
                "status": "permission_denied",
                "error": str(e)
            })
            warnings.append(f"Permission denied for {website.domain}: {e.message}")
        except Exception as e:
            website_results.append({
                "website": website.normalized_url,
                "domain": website.domain,
                "status": "error",
                "error": str(e)
            })
    
    # =========================================================================
    # STEP 4: Process future processes (prepared_only=True)
    # =========================================================================
    
    prepared_scripts = 0
    if request.future_processes:
        for process in request.future_processes:
            for website in valid_websites:
                try:
                    await create_prepared_script(
                        website=website,
                        process_description=process
                    )
                    prepared_scripts += 1
                except Exception as e:
                    warnings.append(f"Failed to prepare '{process}' for {website.domain}: {str(e)}")
    
    # =========================================================================
    # STEP 5: Add warnings for invalid inputs
    # =========================================================================
    
    for invalid in invalid_websites:
        warnings.append(f"Skipped invalid input: '{invalid.original_input}' - {invalid.error}")
    
    return ControlPanelResponse(
        request_id=request_id,
        websites_processed=len(website_results),
        website_results=website_results,
        prepared_scripts=prepared_scripts,
        access_level=access_level,
        access_level_description=permission_service.get_access_level_description(access_level),
        warnings=warnings
    )


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

async def handle_code_gen_only(
    request_id: str,
    websites: List[NormalizedWebsite],
    task_description: str,
    future_processes: List[str],
    depth_level: DepthLevel
) -> ControlPanelResponse:
    """
    Handle Level 3 (CODE_GEN_ONLY) - generate scripts but don't execute.
    
    All scripts are marked prepared_only=True.
    NO execution under any condition.
    """
    
    website_results = []
    prepared_scripts = 0
    warnings = []
    
    for website in websites:
        try:
            # Get or create website in database
            website_doc = await ensure_website_exists(website)
            website_id = str(website_doc["_id"])
            
            # Get or create baseline (no execution required)
            baseline = await baseline_service.get_or_create_baseline(
                website_id=website_id,
                website=website_doc
            )
            baseline_id = baseline.get("_id") or baseline.get("id")
            
            # Create task script with prepared_only=True
            task_script = await create_prepared_script(
                website=website,
                process_description=task_description,
                baseline_id=baseline_id
            )
            prepared_scripts += 1
            
            website_results.append({
                "website": website.normalized_url,
                "domain": website.domain,
                "status": "script_generated",
                "baseline_id": baseline_id,
                "task_script_id": task_script.get("_id") or task_script.get("id"),
                "prepared_only": True,
                "message": "Script generated but NOT executed (Access Level 3)"
            })
            
        except Exception as e:
            website_results.append({
                "website": website.normalized_url,
                "domain": website.domain,
                "status": "error",
                "error": str(e)
            })
    
    # Also create scripts for future processes
    for process in future_processes:
        for website in websites:
            try:
                await create_prepared_script(
                    website=website,
                    process_description=process
                )
                prepared_scripts += 1
            except Exception as e:
                warnings.append(f"Failed to prepare '{process}': {str(e)}")
    
    warnings.append(
        "🔴 Access Level 3 (CODE_GEN_ONLY): All scripts generated with prepared_only=True. "
        "NO execution performed."
    )
    
    return ControlPanelResponse(
        request_id=request_id,
        websites_processed=len(website_results),
        website_results=website_results,
        prepared_scripts=prepared_scripts,
        access_level=AccessLevel.CODE_GEN_ONLY,
        access_level_description=permission_service.get_access_level_description(AccessLevel.CODE_GEN_ONLY),
        warnings=warnings
    )


async def process_single_website(
    website: NormalizedWebsite,
    task_description: str,
    depth_level: DepthLevel,
    access_level: AccessLevel,
    background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    """
    Process a single website with isolated baseline.
    
    Each website gets its own baseline - no cross-domain sharing.
    """
    
    # Ensure website exists in database
    website_doc = await ensure_website_exists(website)
    website_id = str(website_doc["_id"])
    
    # Get or create baseline (isolated per domain)
    baseline = await baseline_service.get_or_create_baseline(
        website_id=website_id,
        website=website_doc
    )
    baseline_id = baseline.get("_id") or baseline.get("id")
    
    # Get or create task script
    task_script = await task_script_service.get_or_create_task_script(
        website_id=website_id,
        baseline_id=baseline_id,
        task_description=task_description,
        website=website_doc,
        baseline=baseline
    )
    task_script_id = task_script.get("_id") or task_script.get("id")
    
    # Validate actions against access level
    actions = task_script.get("actions", [])
    validation = permission_service.validate_action_plan(actions, access_level)
    
    if not validation["allowed"]:
        return {
            "website": website.normalized_url,
            "domain": website.domain,
            "status": "permission_denied",
            "baseline_id": baseline_id,
            "task_script_id": task_script_id,
            "blocked_actions": validation["blocked_actions"],
            "errors": validation["errors"]
        }
    
    # Create execution record
    executions_collection = db.get_collection("executions")
    execution_data = {
        "website_id": website_id,
        "baseline_script_id": baseline_id,
        "task_script_id": task_script_id,
        "task_description": task_description,
        "access_level": access_level.value,
        "depth_level": depth_level.value,
        "status": "pending",
        "created_at": datetime.utcnow()
    }
    result = await executions_collection.insert_one(execution_data)
    execution_id = str(result.inserted_id)
    
    # Queue execution in background (existing safe execution logic)
    # Note: We're not starting execution here due to Python 3.13 Playwright issues
    # In production, this would call the existing execution engine
    
    return {
        "website": website.normalized_url,
        "domain": website.domain,
        "status": "queued",
        "execution_id": execution_id,
        "baseline_id": baseline_id,
        "task_script_id": task_script_id,
        "access_level": access_level.value,
        "message": f"Task queued for {website.domain}"
    }


async def ensure_website_exists(website: NormalizedWebsite) -> Dict[str, Any]:
    """
    Ensure website exists in database, create if not.
    """
    
    websites_collection = db.get_collection("websites")
    
    existing = await websites_collection.find_one({"url": website.normalized_url})
    
    if existing:
        return existing
    
    # Create new website entry
    website_data = {
        "url": website.normalized_url,
        "domain": website.domain,
        "crawl_status": "pending",
        "created_at": datetime.utcnow()
    }
    result = await websites_collection.insert_one(website_data)
    website_data["_id"] = result.inserted_id
    
    return website_data


async def create_prepared_script(
    website: NormalizedWebsite,
    process_description: str,
    baseline_id: str = None
) -> Dict[str, Any]:
    """
    Create a prepared script (prepared_only=True).
    
    This script is generated but CANNOT be executed.
    Used for future_processes and Level 3 access.
    """
    
    task_scripts_collection = db.get_collection("task_scripts")
    
    # Generate task hash
    from app.models.scripts import generate_task_hash
    task_hash = generate_task_hash(process_description)
    
    # Check if already exists
    website_doc = await ensure_website_exists(website)
    website_id = str(website_doc["_id"])
    
    existing = await task_scripts_collection.find_one({
        "website_id": website_id,
        "task_hash": task_hash,
        "prepared_only": True
    })
    
    if existing:
        return existing
    
    # Create new prepared script
    script_data = {
        "website_id": website_id,
        "baseline_script_id": baseline_id,
        "task_description": process_description,
        "task_hash": task_hash,
        "status": "prepared",
        "prepared_only": True,  # CRITICAL: Cannot be executed
        "actions": [],  # Will be populated by AI
        "confidence": 0.0,
        "created_at": datetime.utcnow()
    }
    
    result = await task_scripts_collection.insert_one(script_data)
    script_data["_id"] = str(result.inserted_id)
    
    return script_data


# =============================================================================
# INFO ENDPOINTS
# =============================================================================

@router.get("/access-levels")
async def get_access_levels():
    """Get information about access levels."""
    
    return {
        "levels": [
            {
                "value": AccessLevel.READ_ONLY.value,
                "name": "READ_ONLY",
                "label": "🟢 Read Only",
                "description": "Can access and extract data. Cannot click, submit, or modify.",
                "allowed_actions": permission_service.get_allowed_action_types(AccessLevel.READ_ONLY)
            },
            {
                "value": AccessLevel.LIMITED_ACTION.value,
                "name": "LIMITED_ACTION", 
                "label": "🟡 Limited Action",
                "description": "Can perform limited actions like creating posts. No destructive actions.",
                "allowed_actions": permission_service.get_allowed_action_types(AccessLevel.LIMITED_ACTION)
            },
            {
                "value": AccessLevel.CODE_GEN_ONLY.value,
                "name": "CODE_GEN_ONLY",
                "label": "🔴 Code Generation Only",
                "description": "Scripts generated but NOT executed. All scripts saved with prepared_only=True.",
                "allowed_actions": []
            }
        ]
    }


@router.get("/depth-levels")
async def get_depth_levels():
    """Get information about crawl depth levels."""
    
    return {
        "levels": [
            {
                "value": DepthLevel.SURFACE.value,
                "name": "SURFACE",
                "label": "Layer 1 - Surface Only",
                "description": "Homepage and visible content only."
            },
            {
                "value": DepthLevel.INNER.value,
                "name": "INNER",
                "label": "Layer 2 - Inner Links",
                "description": "Homepage + internal links crawled, data aggregated."
            },
            {
                "value": DepthLevel.MULTI_SITE.value,
                "name": "MULTI_SITE",
                "label": "Layer 3 - Multi-Site Parallel",
                "description": "Multiple websites processed in parallel with isolated baselines."
            }
        ]
    }


@router.post("/normalize-urls")
async def normalize_urls(websites: List[str]):
    """Preview URL normalization without executing."""
    
    normalized = input_normalizer.normalize_websites(websites)
    
    return {
        "results": [
            {
                "original": w.original_input,
                "normalized": w.normalized_url,
                "domain": w.domain,
                "valid": w.is_valid,
                "error": w.error
            }
            for w in normalized
        ]
    }
