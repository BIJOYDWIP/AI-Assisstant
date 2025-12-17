"""
Healing Service - Day 3
=======================
Surgical self-healing of selectors ONLY.

RULES:
- Healing modifies SELECTORS ONLY in task scripts
- No new actions may be added
- No action order may be changed
- Baseline script remains IMMUTABLE
- Max 3 healing attempts per task
- If confidence < 0.7 → don't apply, fall back to dry-run

TRIGGER CONDITIONS (healable):
- Selector not found / timeout
- DOM hash mismatch + selector failure

NON-HEALABLE (do not attempt):
- Network errors
- Page load failures
- Assertion failures
- Invalid user input
"""

from typing import Dict, Any, Optional, List, Tuple
from datetime import datetime
from bson import ObjectId
from bs4 import BeautifulSoup
import re

from app.core.database import db
from app.services.ai_service import gemini_service
from app.services.dom_service import dom_service
from app.models.healing import (
    FailureType, HealingAttempt, HealingResult, SelectorRepairResponse,
    classify_failure, is_healable_failure,
    HEALING_MAX_ATTEMPTS, HEALING_MIN_CONFIDENCE, should_apply_healing
)


class HealingService:
    """
    Surgical self-healing service.
    
    Only heals selector failures.
    Never modifies baseline scripts.
    """
    
    def __init__(self):
        self.collection_name = "healing_logs"
    
    async def attempt_healing(
        self,
        execution_id: str,
        task_script: Dict[str, Any],
        failing_action: Dict[str, Any],
        error_message: str,
        current_html: str,
        current_dom_hash: str,
        baseline_dom_hash: str
    ) -> Tuple[bool, Optional[str], HealingResult]:
        """
        Attempt to heal a failing selector.
        
        Returns: (success, new_selector, healing_result)
        """
        
        task_script_id = task_script.get("_id") or task_script.get("id")
        
        # Create or get healing result
        healing_result = HealingResult(
            execution_id=execution_id,
            task_script_id=task_script_id
        )
        
        # Classify the failure
        failure_type = classify_failure(error_message)
        
        # Check if failure is healable
        if not is_healable_failure(failure_type):
            healing_result.mark_aborted(
                f"Non-healable failure type: {failure_type.value}. "
                "Healing is only allowed for selector issues."
            )
            await self._log_healing_result(healing_result)
            return False, None, healing_result
        
        # Get failing selector
        failing_selector = failing_action.get("selector")
        if not failing_selector:
            healing_result.mark_aborted("No selector found in failing action")
            await self._log_healing_result(healing_result)
            return False, None, healing_result
        
        # Attempt healing (up to max attempts)
        success = False
        new_selector = None
        
        while healing_result.can_attempt():
            attempt = await self._single_healing_attempt(
                failing_action=failing_action,
                failing_selector=failing_selector,
                error_message=error_message,
                failure_type=failure_type,
                current_html=current_html,
                current_dom_hash=current_dom_hash,
                baseline_dom_hash=baseline_dom_hash
            )
            
            healing_result.add_attempt(attempt)
            
            if attempt.success and attempt.new_selector:
                success = True
                new_selector = attempt.new_selector
                break
            
            # If confidence was too low, stop trying
            if attempt.rejection_reason and "confidence" in attempt.rejection_reason.lower():
                break
        
        # Mark result
        if success:
            healing_result.mark_complete(True)
        else:
            healing_result.mark_complete(False)
        
        # Log the complete healing result
        await self._log_healing_result(healing_result)
        
        return success, new_selector, healing_result
    
    async def _single_healing_attempt(
        self,
        failing_action: Dict[str, Any],
        failing_selector: str,
        error_message: str,
        failure_type: FailureType,
        current_html: str,
        current_dom_hash: str,
        baseline_dom_hash: str
    ) -> HealingAttempt:
        """
        Execute a single healing attempt.
        """
        
        attempt = HealingAttempt(
            action_id=failing_action.get("id", "unknown"),
            action_type=failing_action.get("type", "unknown"),
            failure_type=failure_type,
            error_message=error_message,
            old_selector=failing_selector,
            dom_hash_before=baseline_dom_hash,
            dom_hash_after=current_dom_hash
        )
        
        try:
            # Extract DOM fragments for analysis
            dom_fragments = await self._extract_dom_fragments(
                current_html,
                failing_selector,
                failing_action
            )
            
            attempt.dom_fragment_old = dom_fragments.get("old_context")
            attempt.dom_fragment_new = dom_fragments.get("new_context")
            
            # Find similar elements
            similar_elements = await self._find_similar_elements(
                current_html,
                failing_action
            )
            
            # Ask Gemini for repair (JSON only)
            repair_response = await gemini_service.repair_selector(
                failing_selector=failing_selector,
                error_message=error_message,
                dom_changes={
                    "dom_hash_changed": current_dom_hash != baseline_dom_hash,
                    "old_context": dom_fragments.get("old_context"),
                    "new_context": dom_fragments.get("new_context"),
                    "action_type": failing_action.get("type"),
                    "action_description": failing_action.get("description")
                },
                similar_elements=similar_elements
            )
            
            # Check for errors in response
            if "error" in repair_response:
                attempt.rejection_reason = f"AI repair failed: {repair_response.get('error')}"
                return attempt
            
            # Extract repair details
            new_selector = repair_response.get("recommended_selector") or repair_response.get("new_selector")
            confidence = repair_response.get("confidence", 0.0)
            reasoning = repair_response.get("analysis") or repair_response.get("reasoning", "")
            
            attempt.new_selector = new_selector
            attempt.repair_confidence = confidence
            attempt.repair_reasoning = reasoning
            
            # Check confidence gate
            if not should_apply_healing(confidence):
                attempt.applied = False
                attempt.rejection_reason = (
                    f"Healing confidence {confidence:.2f} is below threshold {HEALING_MIN_CONFIDENCE}. "
                    "Falling back to error reporting."
                )
                return attempt
            
            # Validate new selector exists in current DOM
            if new_selector:
                is_valid = await self._validate_selector(current_html, new_selector)
                attempt.validated = is_valid
                
                if not is_valid:
                    # Try fallbacks
                    fallbacks = repair_response.get("fallback_selectors", [])
                    for fallback in fallbacks:
                        if await self._validate_selector(current_html, fallback):
                            attempt.new_selector = fallback
                            attempt.validated = True
                            break
                    
                    if not attempt.validated:
                        attempt.rejection_reason = "New selector not found in current DOM"
                        return attempt
            
            # Mark as applied and successful
            attempt.applied = True
            attempt.success = True
            
            return attempt
            
        except Exception as e:
            attempt.rejection_reason = f"Healing attempt error: {str(e)}"
            return attempt
    
    async def _extract_dom_fragments(
        self,
        html: str,
        failing_selector: str,
        failing_action: Dict[str, Any]
    ) -> Dict[str, str]:
        """
        Extract relevant DOM fragments for AI analysis.
        """
        
        soup = BeautifulSoup(html, 'lxml')
        
        fragments = {
            "old_context": "",
            "new_context": ""
        }
        
        # Try to find elements matching action description
        action_type = failing_action.get("type", "")
        description = failing_action.get("description", "")
        
        # Get context around where element should be
        if action_type in ["click", "hover"]:
            # Look for buttons, links, interactive elements
            buttons = soup.find_all(['button', 'a', '[role="button"]'])
            if buttons:
                fragments["new_context"] = "\n".join([str(b)[:500] for b in buttons[:5]])
        
        elif action_type in ["fill", "select"]:
            # Look for form elements
            inputs = soup.find_all(['input', 'textarea', 'select'])
            if inputs:
                fragments["new_context"] = "\n".join([str(i)[:500] for i in inputs[:5]])
        
        # Try to get parent context of similar elements
        try:
            # CSS selector might not work, try finding by parts
            selector_parts = re.findall(r'[\w-]+', failing_selector)
            for part in selector_parts:
                if len(part) > 3:  # Skip short parts
                    matches = soup.find_all(attrs={"class": re.compile(part)})
                    if matches:
                        fragments["old_context"] = str(matches[0].parent)[:1000]
                        break
        except:
            pass
        
        return fragments
    
    async def _find_similar_elements(
        self,
        html: str,
        failing_action: Dict[str, Any]
    ) -> List[str]:
        """
        Find elements that might be similar to what we're looking for.
        """
        
        soup = BeautifulSoup(html, 'lxml')
        similar = []
        
        action_type = failing_action.get("type", "")
        description = failing_action.get("description", "").lower()
        
        # Extract keywords from description
        keywords = [w for w in description.split() if len(w) > 3]
        
        if action_type in ["click", "hover"]:
            # Find buttons and links
            for element in soup.find_all(['button', 'a', 'div[role="button"]', 'span[role="button"]']):
                text = element.get_text(strip=True).lower()
                
                # Check if any keyword matches
                if any(k in text for k in keywords):
                    selector = self._generate_selector(element)
                    if selector:
                        similar.append(selector)
        
        elif action_type in ["fill", "select"]:
            # Find form elements
            for element in soup.find_all(['input', 'textarea', 'select']):
                name = (element.get('name') or '').lower()
                label = (element.get('aria-label') or '').lower()
                placeholder = (element.get('placeholder') or '').lower()
                
                combined = f"{name} {label} {placeholder}"
                
                if any(k in combined for k in keywords):
                    selector = self._generate_selector(element)
                    if selector:
                        similar.append(selector)
        
        return similar[:5]  # Return top 5
    
    def _generate_selector(self, element) -> Optional[str]:
        """Generate a stable CSS selector for an element."""
        
        # Priority: data-testid > id > aria-label > name > role+text
        
        if element.get('data-testid'):
            return f"[data-testid='{element.get('data-testid')}']"
        
        if element.get('id') and not self._is_random_id(element.get('id')):
            return f"#{element.get('id')}"
        
        if element.get('aria-label'):
            return f"[aria-label='{element.get('aria-label')}']"
        
        if element.get('name'):
            return f"[name='{element.get('name')}']"
        
        if element.get('role'):
            text = element.get_text(strip=True)[:30]
            if text:
                return f"[role='{element.get('role')}']:has-text('{text}')"
        
        # Fallback: tag + text
        text = element.get_text(strip=True)[:30]
        if text:
            return f"{element.name}:has-text('{text}')"
        
        return None
    
    def _is_random_id(self, id_value: str) -> bool:
        """Check if ID looks random/dynamic."""
        patterns = [
            r'^[a-f0-9]{8,}$',
            r'^[a-f0-9-]{36}$',
            r'^\d{10,}$',
            r'^_[a-z0-9]{6,}$',
        ]
        return any(re.match(p, id_value) for p in patterns)
    
    async def _validate_selector(self, html: str, selector: str) -> bool:
        """
        Validate that a selector finds an element in the HTML.
        """
        try:
            soup = BeautifulSoup(html, 'lxml')
            
            # Handle Playwright-style selectors
            if ':has-text(' in selector:
                # Convert to basic search
                match = re.match(r"(.+):has-text\('(.+)'\)", selector)
                if match:
                    tag_or_attr = match.group(1)
                    text = match.group(2)
                    elements = soup.find_all(string=re.compile(text, re.IGNORECASE))
                    return len(elements) > 0
            
            # Try CSS selector
            elements = soup.select(selector)
            return len(elements) > 0
            
        except Exception:
            return False
    
    async def apply_selector_fix(
        self,
        task_script_id: str,
        action_id: str,
        old_selector: str,
        new_selector: str
    ) -> bool:
        """
        Apply a selector fix to a task script.
        
        IMPORTANT: This modifies TASK SCRIPT only, never baseline.
        """
        
        collection = db.get_collection("task_scripts")
        
        try:
            # Get task script
            task_script = await collection.find_one({"_id": ObjectId(task_script_id)})
            if not task_script:
                return False
            
            # Find and update the action
            actions = task_script.get("actions", [])
            updated = False
            
            for action in actions:
                if action.get("id") == action_id and action.get("selector") == old_selector:
                    action["selector"] = new_selector
                    
                    # Track healing history on the action
                    if "healing_history" not in action:
                        action["healing_history"] = []
                    
                    action["healing_history"].append({
                        "timestamp": datetime.utcnow().isoformat(),
                        "old_selector": old_selector,
                        "new_selector": new_selector
                    })
                    
                    updated = True
                    break
            
            if updated:
                await collection.update_one(
                    {"_id": ObjectId(task_script_id)},
                    {"$set": {
                        "actions": actions,
                        "updated_at": datetime.utcnow()
                    }}
                )
                return True
            
            return False
            
        except Exception as e:
            print(f"[HealingService] Error applying fix: {e}")
            return False
    
    async def _log_healing_result(self, result: HealingResult):
        """Log healing result to database."""
        
        collection = db.get_collection(self.collection_name)
        
        await collection.insert_one(result.model_dump())
    
    async def get_healing_history(
        self,
        task_script_id: str
    ) -> List[Dict[str, Any]]:
        """Get healing history for a task script."""
        
        collection = db.get_collection(self.collection_name)
        
        history = await collection.find(
            {"task_script_id": task_script_id}
        ).sort("started_at", -1).to_list(length=100)
        
        for item in history:
            item["_id"] = str(item["_id"])
        
        return history


# Singleton instance
healing_service = HealingService()
