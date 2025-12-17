"""
Control Panel Models
====================
Request/response models for the 5-input control panel.

All permission restrictions are ADDITIVE - they never weaken existing safety rules.
"""

from pydantic import BaseModel, Field
from typing import List, Optional
from enum import Enum


# =============================================================================
# ACCESS LEVELS
# =============================================================================

class AccessLevel(int, Enum):
    """
    Permission levels for execution.
    
    🟢 Level 1 - READ_ONLY:
        - Can access website
        - Can read & extract data
        - ❌ Cannot click/submit/post/edit/delete
    
    🟡 Level 2 - LIMITED_ACTION:
        - Read + limited actions
        - Can create posts, send messages, upload
        - ❌ No destructive actions (delete, remove, modify account)
    
    🔴 Level 3 - CODE_GEN_ONLY:
        - Generate Playwright code for ALL flows
        - ❌ NO EXECUTION under any condition
        - All scripts stored with prepared_only=True
    """
    
    READ_ONLY = 1
    LIMITED_ACTION = 2
    CODE_GEN_ONLY = 3


class DepthLevel(int, Enum):
    """
    Crawl depth / layer level.
    
    Layer 1 - SURFACE:
        - Homepage only
        - Visible content
    
    Layer 2 - INNER:
        - Homepage + internal links
        - Data aggregated from sub-pages
    
    Layer 3 - MULTI_SITE:
        - Multiple websites in parallel
        - One baseline per site (isolated)
    """
    
    SURFACE = 1
    INNER = 2
    MULTI_SITE = 3


# =============================================================================
# REQUEST MODELS
# =============================================================================

class ControlPanelRequest(BaseModel):
    """
    Main request from the 5-input control panel.
    """
    
    # Input 1: Website Target(s)
    websites: List[str] = Field(
        ...,
        description="Website targets (e.g., 'google', 'linkedin', 'example.com')",
        min_length=1
    )
    
    # Input 2: Task Description
    task_description: str = Field(
        ...,
        description="Natural language task description",
        min_length=3
    )
    
    # Input 3: Depth Level
    depth_level: DepthLevel = Field(
        default=DepthLevel.SURFACE,
        description="How deep should the system go"
    )
    
    # Input 4: Future Processes (prepared_only)
    future_processes: List[str] = Field(
        default_factory=list,
        description="Additional workflows to prepare (no execution)"
    )
    
    # Input 5: Access Level
    access_level: AccessLevel = Field(
        default=AccessLevel.READ_ONLY,
        description="System access level - controls what actions are allowed"
    )


class NormalizedWebsite(BaseModel):
    """
    A website after URL normalization.
    """
    
    original_input: str
    normalized_url: str
    domain: str
    is_valid: bool = True
    error: Optional[str] = None


class ControlPanelResponse(BaseModel):
    """
    Response from control panel execution.
    """
    
    request_id: str
    websites_processed: int
    
    # Per-website results
    website_results: List[dict]
    
    # Scripts generated (for future_processes)
    prepared_scripts: int = 0
    
    # Access level applied
    access_level: AccessLevel
    access_level_description: str
    
    # Warnings/info
    warnings: List[str] = Field(default_factory=list)


# =============================================================================
# ACTION TYPE PERMISSIONS
# =============================================================================

# Actions blocked at READ_ONLY level
BLOCKED_AT_READ_ONLY = {
    "click", "fill", "select", "check", "submit",
    "hover", "drag", "drop", "upload", "download",
    "press", "type"
}

# Actions blocked at LIMITED_ACTION level (in addition to general destructive)
BLOCKED_AT_LIMITED = {
    "delete", "remove", "clear_all", "reset",
    "change_password", "modify_account", "disconnect",
    "revoke", "unsubscribe", "deactivate"
}

# At CODE_GEN_ONLY, ALL execution is blocked
# This is enforced at the execution layer, not action type


def get_blocked_actions(level: AccessLevel) -> set:
    """Get the set of blocked action types for a given access level."""
    
    if level == AccessLevel.CODE_GEN_ONLY:
        return {"*"}  # All actions blocked from execution
    
    if level == AccessLevel.READ_ONLY:
        return BLOCKED_AT_READ_ONLY
    
    if level == AccessLevel.LIMITED_ACTION:
        return BLOCKED_AT_LIMITED
    
    return set()


def is_action_allowed(action_type: str, level: AccessLevel) -> bool:
    """
    Check if an action type is allowed at the given access level.
    
    NOTE: This is ADDITIVE to existing safety rules:
    - Confidence gating still applies
    - prepared_only flag still blocks execution
    - Baseline immutability preserved
    - Healing rules unchanged
    """
    
    if level == AccessLevel.CODE_GEN_ONLY:
        return False  # Nothing allowed to execute
    
    blocked = get_blocked_actions(level)
    action_lower = action_type.lower()
    
    if action_lower in blocked:
        return False
    
    # Check for partial matches (e.g., "click_submit" blocked by "click")
    for blocked_action in blocked:
        if blocked_action in action_lower:
            return False
    
    return True
