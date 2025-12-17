"""
Permission Service
==================
Enforces access level restrictions on actions.

CRITICAL: This service is ADDITIVE ONLY.
It NEVER weakens or overrides:
- Confidence gating
- prepared_only flag  
- Baseline immutability
- Selector-only healing rules
"""

from typing import Optional, List, Dict, Any
from app.models.control_panel import (
    AccessLevel, 
    is_action_allowed, 
    get_blocked_actions,
    BLOCKED_AT_READ_ONLY,
    BLOCKED_AT_LIMITED
)
from app.models.actions import ActionType


class PermissionDeniedError(Exception):
    """Raised when an action is blocked by permission settings."""
    
    def __init__(self, message: str, action_type: str, access_level: AccessLevel):
        self.message = message
        self.action_type = action_type
        self.access_level = access_level
        super().__init__(message)


class PermissionService:
    """
    Enforces access level restrictions.
    
    RULES:
    - Level 1 (READ_ONLY): Can only read/extract, no clicks/fills
    - Level 2 (LIMITED_ACTION): Can create/send, no destructive actions
    - Level 3 (CODE_GEN_ONLY): NO execution, only script generation
    
    This is ADDITIVE to existing safety:
    - Confidence gating still applies
    - prepared_only still blocks execution
    - Baseline immutability preserved
    - Healing rules unchanged
    """
    
    def __init__(self):
        pass
    
    def check_execution_allowed(self, access_level: AccessLevel) -> bool:
        """
        Check if ANY execution is allowed at this access level.
        
        Level 3 (CODE_GEN_ONLY) = HARD WALL, no execution.
        """
        
        return access_level != AccessLevel.CODE_GEN_ONLY
    
    def check_action_allowed(
        self, 
        action_type: str, 
        access_level: AccessLevel
    ) -> bool:
        """
        Check if a specific action type is allowed.
        
        Returns True if allowed, False if blocked.
        """
        
        # Level 3 blocks ALL execution
        if access_level == AccessLevel.CODE_GEN_ONLY:
            return False
        
        return is_action_allowed(action_type, access_level)
    
    def validate_action_plan(
        self,
        actions: List[Dict[str, Any]],
        access_level: AccessLevel
    ) -> Dict[str, Any]:
        """
        Validate an entire action plan against access level.
        
        Returns:
            {
                "allowed": bool,
                "blocked_actions": list of blocked action types,
                "allowed_actions": list of allowed action types,
                "errors": list of error messages
            }
        """
        
        result = {
            "allowed": True,
            "blocked_actions": [],
            "allowed_actions": [],
            "errors": []
        }
        
        # Level 3 blocks everything
        if access_level == AccessLevel.CODE_GEN_ONLY:
            result["allowed"] = False
            result["errors"].append(
                "Access Level 3 (CODE_GEN_ONLY) does not allow any execution. "
                "Scripts are generated with prepared_only=True."
            )
            for action in actions:
                action_type = action.get("type", "unknown")
                result["blocked_actions"].append(action_type)
            return result
        
        # Check each action
        for action in actions:
            action_type = action.get("type", "unknown")
            
            if self.check_action_allowed(action_type, access_level):
                result["allowed_actions"].append(action_type)
            else:
                result["allowed"] = False
                result["blocked_actions"].append(action_type)
                result["errors"].append(
                    f"Action '{action_type}' is not allowed at "
                    f"Access Level {access_level.value} ({access_level.name})"
                )
        
        return result
    
    def filter_actions(
        self,
        actions: List[Dict[str, Any]],
        access_level: AccessLevel
    ) -> List[Dict[str, Any]]:
        """
        Filter actions to only include those allowed at the access level.
        
        Warning: At Level 3, returns empty list.
        """
        
        if access_level == AccessLevel.CODE_GEN_ONLY:
            return []
        
        return [
            action for action in actions
            if self.check_action_allowed(action.get("type", ""), access_level)
        ]
    
    def get_access_level_description(self, level: AccessLevel) -> str:
        """Get human-readable description of access level."""
        
        descriptions = {
            AccessLevel.READ_ONLY: (
                "🟢 READ ONLY: Can access and extract data. "
                "Cannot click, submit, post, edit, or delete."
            ),
            AccessLevel.LIMITED_ACTION: (
                "🟡 LIMITED ACTION: Can read and perform limited actions "
                "(create posts, send messages). Cannot delete or modify accounts."
            ),
            AccessLevel.CODE_GEN_ONLY: (
                "🔴 CODE GENERATION ONLY: Scripts are generated but NOT executed. "
                "All scripts stored with prepared_only=True."
            )
        }
        return descriptions.get(level, "Unknown access level")
    
    def get_allowed_action_types(self, level: AccessLevel) -> List[str]:
        """Get list of allowed action types for an access level."""
        
        if level == AccessLevel.CODE_GEN_ONLY:
            return []  # None allowed for execution
        
        # Navigation and extraction always allowed
        always_allowed = [
            "goto", "wait", "wait_for_selector", 
            "extract_text", "extract_html", "screenshot",
            "assert_visible", "assert_text"
        ]
        
        if level == AccessLevel.READ_ONLY:
            return always_allowed
        
        if level == AccessLevel.LIMITED_ACTION:
            return always_allowed + [
                "click", "fill", "select", "hover",
                "type", "press", "upload"
            ]
        
        return always_allowed


# Singleton instance
permission_service = PermissionService()
