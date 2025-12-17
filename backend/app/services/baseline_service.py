"""
Baseline Service - Day 2
========================
Manages baseline script creation and retrieval.

RULES:
- ONE baseline per website only
- Baseline is IMMUTABLE after creation
- Never modified by task execution or self-healing
"""

from typing import Optional, Dict, Any
from datetime import datetime
from bson import ObjectId

from app.core.database import db
from app.services.dom_service import dom_service
from app.services.ai_service import gemini_service
from app.services.playwright_service import playwright_executor
from app.models.scripts import (
    BaselineScript, StableSelector, BaselineStatus,
    generate_task_hash
)
from app.models.actions import ActionPlan, Action, ActionType, PageReadyCheck


class BaselineService:
    """
    Service for managing baseline scripts.
    
    Ensures ONE baseline per website, immutable after creation.
    """
    
    def __init__(self):
        self.collection_name = "baselines"
    
    async def get_baseline(self, website_id: str) -> Optional[Dict[str, Any]]:
        """
        Get the baseline for a website.
        Returns None if no baseline exists.
        """
        
        collection = db.get_collection(self.collection_name)
        baseline = await collection.find_one({"website_id": website_id})
        
        if baseline:
            baseline["_id"] = str(baseline["_id"])
        
        return baseline
    
    async def get_or_create_baseline(
        self, 
        website_id: str,
        website: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Get existing baseline or create a new one.
        
        If baseline exists, returns it (never recreates).
        If no baseline, creates one and locks it.
        """
        
        # Check for existing baseline
        existing = await self.get_baseline(website_id)
        
        if existing:
            # Baseline exists - check if DOM changed
            if existing.get("status") == BaselineStatus.ACTIVE.value:
                # Check for DOM changes (flag only, don't fix)
                await self._check_dom_changes(existing, website)
            
            return existing
        
        # Create new baseline
        return await self._create_baseline(website_id, website)
    
    async def _create_baseline(
        self, 
        website_id: str, 
        website: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create a new baseline for a website.
        This is called ONCE per website.
        """
        
        collection = db.get_collection(self.collection_name)
        url = website.get("url")
        
        # Get current page content for DOM hash
        page_content = await playwright_executor.get_page_content(url)
        
        if not page_content.get("success"):
            raise Exception(f"Failed to load page: {page_content.get('error')}")
        
        # Generate DOM hash
        dom_hash = dom_service.generate_dom_hash(page_content["html"])
        
        # Extract stable selectors from page analysis
        page_analysis = website.get("page_analysis", {})
        stable_selectors = dom_service.extract_stable_selectors(
            page_content["html"], 
            page_analysis
        )
        
        # Build navigation actions
        navigation_actions = [
            {
                "id": "nav-1",
                "type": ActionType.GOTO.value,
                "value": url,
                "timeout_ms": 30000,
                "description": f"Navigate to {url}"
            },
            {
                "id": "nav-2",
                "type": ActionType.WAIT_FOR_NAVIGATION.value,
                "timeout_ms": 10000,
                "description": "Wait for page to load"
            }
        ]
        
        # Build page ready checks
        page_ready_checks = [
            {
                "id": "ready-1",
                "type": "network_idle",
                "value": "",
                "timeout_ms": 10000,
                "description": "Wait for network to be idle"
            }
        ]
        
        # Add selector-based ready checks for key elements
        if page_analysis.get("forms"):
            first_form = page_analysis["forms"][0]
            if first_form.get("submit_selector"):
                page_ready_checks.append({
                    "id": "ready-2",
                    "type": "selector_exists",
                    "value": first_form["submit_selector"],
                    "timeout_ms": 10000,
                    "description": "Wait for form to be present"
                })
        
        # Build popup handlers (cookie banners, etc.)
        popup_handlers = await self._detect_popup_handlers(page_analysis)
        
        # Create baseline document
        baseline_data = {
            "website_id": website_id,
            "version": 1,
            "status": BaselineStatus.ACTIVE.value,
            "dom_hash": dom_hash,
            "url": url,
            "domain": website.get("domain"),
            "page_title": page_content.get("title"),
            "navigation_actions": navigation_actions,
            "page_ready_checks": page_ready_checks,
            "stable_selectors": stable_selectors,
            "popup_handlers": popup_handlers,
            "created_at": datetime.utcnow(),
            "locked_at": datetime.utcnow(),  # Lock immediately
            "dom_change_detected": False,
            "dom_change_detected_at": None,
        }
        
        # Insert and return
        result = await collection.insert_one(baseline_data)
        baseline_data["_id"] = str(result.inserted_id)
        
        # Update website with baseline reference
        websites_collection = db.get_collection("websites")
        await websites_collection.update_one(
            {"_id": ObjectId(website_id)},
            {"$set": {"baseline_script_id": str(result.inserted_id)}}
        )
        
        return baseline_data
    
    async def _check_dom_changes(
        self, 
        baseline: Dict[str, Any], 
        website: Dict[str, Any]
    ) -> bool:
        """
        Check if DOM has changed from baseline.
        
        Day 2: DETECTION ONLY - flags the change but does NOT fix.
        Day 3: Will add healing logic.
        """
        
        try:
            # Get current page content
            page_content = await playwright_executor.get_page_content(website.get("url"))
            
            if not page_content.get("success"):
                return False
            
            # Check DOM hash
            changed, current_hash, result = dom_service.check_dom_changed(
                page_content["html"],
                baseline.get("dom_hash", "")
            )
            
            if changed:
                # FLAG the change but do NOT modify baseline
                collection = db.get_collection(self.collection_name)
                await collection.update_one(
                    {"_id": ObjectId(baseline["_id"])},
                    {"$set": {
                        "status": BaselineStatus.STALE.value,
                        "dom_change_detected": True,
                        "dom_change_detected_at": datetime.utcnow(),
                        # Store the new hash for reference, but baseline itself is unchanged
                        "detected_new_hash": current_hash,
                    }}
                )
                
                print(f"[BaselineService] DOM change detected for {website.get('url')}")
                return True
            
            return False
            
        except Exception as e:
            print(f"[BaselineService] Error checking DOM changes: {e}")
            return False
    
    async def _detect_popup_handlers(
        self, 
        page_analysis: Dict[str, Any]
    ) -> list:
        """
        Detect common popups that need handling (cookie banners, modals).
        """
        
        handlers = []
        
        # Common cookie banner patterns
        cookie_patterns = [
            {"selector": "[id*='cookie'] button", "action": "click"},
            {"selector": "[class*='cookie'] button", "action": "click"},
            {"selector": "button:has-text('Accept')", "action": "click"},
            {"selector": "button:has-text('Accept All')", "action": "click"},
            {"selector": "[aria-label*='cookie']", "action": "click"},
        ]
        
        for pattern in cookie_patterns:
            handlers.append({
                "type": "cookie_banner",
                "selector": pattern["selector"],
                "action": pattern["action"],
                "optional": True,
                "timeout_ms": 2000
            })
        
        return handlers
    
    async def get_baseline_by_id(self, baseline_id: str) -> Optional[Dict[str, Any]]:
        """Get baseline by its ID."""
        
        collection = db.get_collection(self.collection_name)
        
        try:
            baseline = await collection.find_one({"_id": ObjectId(baseline_id)})
            if baseline:
                baseline["_id"] = str(baseline["_id"])
            return baseline
        except:
            return None
    
    async def is_baseline_stale(self, baseline_id: str) -> bool:
        """Check if a baseline is marked as stale."""
        
        baseline = await self.get_baseline_by_id(baseline_id)
        if not baseline:
            return True
        
        return baseline.get("status") == BaselineStatus.STALE.value


# Singleton instance
baseline_service = BaselineService()
