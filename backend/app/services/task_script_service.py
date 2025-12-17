"""
Task Script Service - Day 2
============================
Manages task-specific scripts that reference baselines.

RULES:
- Every user request generates a task script
- Task scripts MUST reference a baseline_script_id
- Task scripts do NOT duplicate baseline logic
- Task scripts can be deleted/recreated safely
"""

from typing import Optional, Dict, Any, List
from datetime import datetime
from bson import ObjectId

from app.core.database import db
from app.services.ai_service import gemini_service
from app.services.baseline_service import baseline_service
from app.models.scripts import (
    TaskScript, TaskScriptStatus, generate_task_hash
)
from app.models.actions import ActionPlan


class TaskScriptService:
    """
    Service for managing task-specific scripts.
    
    Task scripts are lightweight and reference baselines for setup.
    """
    
    def __init__(self):
        self.collection_name = "task_scripts"
    
    async def get_task_script(
        self, 
        website_id: str, 
        task_description: str
    ) -> Optional[Dict[str, Any]]:
        """
        Get existing task script for a website + task combination.
        Uses task_hash for matching.
        """
        
        collection = db.get_collection(self.collection_name)
        task_hash = generate_task_hash(task_description)
        
        script = await collection.find_one({
            "website_id": website_id,
            "task_hash": task_hash,
            "status": {"$ne": TaskScriptStatus.DEPRECATED.value}
        })
        
        if script:
            script["_id"] = str(script["_id"])
        
        return script
    
    async def get_or_create_task_script(
        self,
        website_id: str,
        baseline_id: str,
        task_description: str,
        website: Dict[str, Any],
        baseline: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Get existing task script or create a new one.
        Task script always references the baseline.
        """
        
        # Check for existing task script
        existing = await self.get_task_script(website_id, task_description)
        
        if existing:
            # Verify it references the correct baseline
            if existing.get("baseline_script_id") == baseline_id:
                return existing
            else:
                # Baseline changed - deprecate old script and create new
                await self._deprecate_script(existing["_id"])
        
        # Create new task script
        return await self._create_task_script(
            website_id=website_id,
            baseline_id=baseline_id,
            task_description=task_description,
            website=website,
            baseline=baseline
        )
    
    async def _create_task_script(
        self,
        website_id: str,
        baseline_id: str,
        task_description: str,
        website: Dict[str, Any],
        baseline: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create a new task script.
        
        Uses AI to generate task-specific actions only.
        Navigation and setup are handled by baseline.
        """
        
        collection = db.get_collection(self.collection_name)
        
        # Generate action plan for task-specific actions only
        action_plan = await gemini_service.generate_action_plan(
            url=website.get("url"),
            task=task_description,
            page_analysis=website.get("page_analysis", {}),
            available_selectors=baseline.get("stable_selectors")
        )
        
        # Build task script document
        task_script_data = {
            "website_id": website_id,
            "baseline_script_id": baseline_id,  # REQUIRED reference
            "task_description": task_description,
            "task_hash": generate_task_hash(task_description),
            "status": TaskScriptStatus.DRAFT.value,
            "actions": [action.model_dump() for action in action_plan.actions],
            "confidence": action_plan.confidence,
            "reasoning": action_plan.reasoning,
            "warnings": action_plan.warnings,
            "execution_count": 0,
            "success_count": 0,
            "failure_count": 0,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        }
        
        # Insert and return
        result = await collection.insert_one(task_script_data)
        task_script_data["_id"] = str(result.inserted_id)
        
        return task_script_data
    
    async def update_execution_stats(
        self,
        task_script_id: str,
        success: bool
    ):
        """Update task script execution statistics."""
        
        collection = db.get_collection(self.collection_name)
        
        update_fields = {
            "$inc": {
                "execution_count": 1,
                "success_count": 1 if success else 0,
                "failure_count": 0 if success else 1,
            },
            "$set": {
                "last_executed_at": datetime.utcnow(),
                "updated_at": datetime.utcnow(),
            }
        }
        
        # Update status based on success
        if success:
            update_fields["$set"]["status"] = TaskScriptStatus.VALIDATED.value
        
        await collection.update_one(
            {"_id": ObjectId(task_script_id)},
            update_fields
        )
    
    async def _deprecate_script(self, script_id: str):
        """Mark a task script as deprecated."""
        
        collection = db.get_collection(self.collection_name)
        
        await collection.update_one(
            {"_id": ObjectId(script_id)},
            {"$set": {
                "status": TaskScriptStatus.DEPRECATED.value,
                "updated_at": datetime.utcnow()
            }}
        )
    
    async def delete_task_script(self, script_id: str) -> bool:
        """
        Delete a task script.
        
        This does NOT affect the baseline in any way.
        """
        
        collection = db.get_collection(self.collection_name)
        
        try:
            result = await collection.delete_one({"_id": ObjectId(script_id)})
            return result.deleted_count > 0
        except:
            return False
    
    async def get_task_scripts_for_website(
        self, 
        website_id: str,
        include_deprecated: bool = False
    ) -> List[Dict[str, Any]]:
        """Get all task scripts for a website."""
        
        collection = db.get_collection(self.collection_name)
        
        query = {"website_id": website_id}
        if not include_deprecated:
            query["status"] = {"$ne": TaskScriptStatus.DEPRECATED.value}
        
        scripts = await collection.find(query).sort("created_at", -1).to_list(length=100)
        
        for script in scripts:
            script["_id"] = str(script["_id"])
        
        return scripts
    
    async def get_task_script_by_id(self, script_id: str) -> Optional[Dict[str, Any]]:
        """Get task script by ID."""
        
        collection = db.get_collection(self.collection_name)
        
        try:
            script = await collection.find_one({"_id": ObjectId(script_id)})
            if script:
                script["_id"] = str(script["_id"])
            return script
        except:
            return None


# Singleton instance
task_script_service = TaskScriptService()
