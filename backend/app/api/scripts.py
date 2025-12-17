from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import datetime
from bson import ObjectId

from app.core.database import db
from app.services import gemini_service, playwright_executor
from app.models import PlaywrightScript, ScriptStatus

router = APIRouter(prefix="/scripts", tags=["scripts"])


class GenerateScriptRequest(BaseModel):
    website_id: str
    task: str
    use_existing: bool = True


class GenerateScriptResponse(BaseModel):
    script_id: str
    website_id: str
    task: str
    status: str
    script_code: Optional[str] = None
    confidence: Optional[float] = None
    message: str


@router.post("/generate", response_model=GenerateScriptResponse)
async def generate_script(request: GenerateScriptRequest):
    """
    Generate a Playwright script for a task.
    - Checks if similar script exists
    - Uses AI to generate new script if needed
    """
    
    websites_collection = db.get_collection("websites")
    scripts_collection = db.get_collection("scripts")
    
    # Get website data
    try:
        website = await websites_collection.find_one({"_id": ObjectId(request.website_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid website ID")
    
    if not website:
        raise HTTPException(status_code=404, detail="Website not found. Analyze it first.")
    
    if website.get("crawl_status") != "complete":
        raise HTTPException(
            status_code=400, 
            detail=f"Website analysis not complete. Status: {website.get('crawl_status')}"
        )
    
    # Check for existing similar scripts
    if request.use_existing:
        existing_scripts = await scripts_collection.find({
            "website_id": request.website_id,
            "status": {"$ne": ScriptStatus.DEPRECATED.value}
        }).to_list(length=10)
        
        # Simple task matching (could be improved with embeddings)
        for script in existing_scripts:
            if script.get("task_description", "").lower() == request.task.lower():
                return GenerateScriptResponse(
                    script_id=str(script["_id"]),
                    website_id=request.website_id,
                    task=request.task,
                    status="existing",
                    script_code=script.get("script_code"),
                    confidence=script.get("success_rate", 0.5),
                    message="Found existing script for this task."
                )
    else:
        existing_scripts = []
    
    # Generate new script with AI
    page_analysis = website.get("page_analysis", {})
    
    # Get existing scripts for context
    existing_code = [
        {"task": s.get("task_description"), "code": s.get("script_code")[:500]}
        for s in existing_scripts[:3]
    ] if existing_scripts else None
    
    ai_result = await gemini_service.generate_playwright_script(
        url=website.get("url"),
        task=request.task,
        page_analysis=page_analysis,
        existing_scripts=existing_code
    )
    
    if "error" in ai_result:
        raise HTTPException(
            status_code=500,
            detail=f"AI generation failed: {ai_result.get('error')}"
        )
    
    # Store the script
    script_data = {
        "website_id": request.website_id,
        "version": 1,
        "task_description": request.task,
        "script_code": ai_result.get("script_code", ""),
        "selectors": ai_result.get("selectors_used", {}),
        "steps": ai_result.get("steps", []),
        "status": ScriptStatus.DRAFT.value,
        "success_rate": 0.0,
        "execution_count": 0,
        "confidence": ai_result.get("confidence", 0.5),
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow(),
    }
    
    result = await scripts_collection.insert_one(script_data)
    
    return GenerateScriptResponse(
        script_id=str(result.inserted_id),
        website_id=request.website_id,
        task=request.task,
        status="generated",
        script_code=ai_result.get("script_code"),
        confidence=ai_result.get("confidence"),
        message="New script generated successfully."
    )


@router.get("/{script_id}")
async def get_script(script_id: str):
    """Get script by ID."""
    
    scripts_collection = db.get_collection("scripts")
    
    try:
        script = await scripts_collection.find_one({"_id": ObjectId(script_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid script ID")
    
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    
    script["_id"] = str(script["_id"])
    return script


@router.get("/website/{website_id}")
async def list_scripts_for_website(website_id: str):
    """List all scripts for a website."""
    
    scripts_collection = db.get_collection("scripts")
    
    scripts = await scripts_collection.find(
        {"website_id": website_id}
    ).sort("created_at", -1).to_list(length=50)
    
    for script in scripts:
        script["_id"] = str(script["_id"])
    
    return {"scripts": scripts, "count": len(scripts)}


@router.put("/{script_id}")
async def update_script(script_id: str, script_code: str, task_description: Optional[str] = None):
    """Update a script."""
    
    scripts_collection = db.get_collection("scripts")
    
    update_data = {
        "script_code": script_code,
        "updated_at": datetime.utcnow(),
    }
    
    if task_description:
        update_data["task_description"] = task_description
    
    try:
        result = await scripts_collection.update_one(
            {"_id": ObjectId(script_id)},
            {"$set": update_data, "$inc": {"version": 1}}
        )
    except:
        raise HTTPException(status_code=400, detail="Invalid script ID")
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Script not found")
    
    return {"message": "Script updated successfully", "script_id": script_id}


@router.delete("/{script_id}")
async def delete_script(script_id: str):
    """Delete a script."""
    
    scripts_collection = db.get_collection("scripts")
    
    try:
        result = await scripts_collection.delete_one({"_id": ObjectId(script_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid script ID")
    
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Script not found")
    
    return {"message": "Script deleted successfully"}


@router.post("/{script_id}/deprecate")
async def deprecate_script(script_id: str):
    """Mark a script as deprecated."""
    
    scripts_collection = db.get_collection("scripts")
    
    try:
        result = await scripts_collection.update_one(
            {"_id": ObjectId(script_id)},
            {"$set": {"status": ScriptStatus.DEPRECATED.value, "updated_at": datetime.utcnow()}}
        )
    except:
        raise HTTPException(status_code=400, detail="Invalid script ID")
    
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Script not found")
    
    return {"message": "Script deprecated successfully"}


@router.post("/{script_id}/validate")
async def validate_script(script_id: str):
    """Validate a script by running it in dry-run mode."""
    
    scripts_collection = db.get_collection("scripts")
    websites_collection = db.get_collection("websites")
    
    try:
        script = await scripts_collection.find_one({"_id": ObjectId(script_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid script ID")
    
    if not script:
        raise HTTPException(status_code=404, detail="Script not found")
    
    # Get website URL
    website = await websites_collection.find_one({"_id": ObjectId(script["website_id"])})
    if not website:
        raise HTTPException(status_code=404, detail="Associated website not found")
    
    # Basic syntax validation
    script_code = script.get("script_code", "")
    
    try:
        compile(script_code, '<string>', 'exec')
        syntax_valid = True
        syntax_error = None
    except SyntaxError as e:
        syntax_valid = False
        syntax_error = str(e)
    
    # Validate selectors
    selectors = script.get("selectors", {})
    selector_results = {}
    
    for name, selector in selectors.items():
        result = await playwright_executor.validate_selector(website["url"], selector)
        selector_results[name] = result
    
    # Update script status
    if syntax_valid and all(r.get("valid", False) for r in selector_results.values()):
        await scripts_collection.update_one(
            {"_id": ObjectId(script_id)},
            {"$set": {"status": ScriptStatus.VALIDATED.value, "updated_at": datetime.utcnow()}}
        )
        status = "validated"
    else:
        status = "invalid"
    
    return {
        "script_id": script_id,
        "status": status,
        "syntax_valid": syntax_valid,
        "syntax_error": syntax_error,
        "selector_validation": selector_results,
    }
