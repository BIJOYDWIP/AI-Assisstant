"""
Action Schema Models - LOCKED ON DAY 1
======================================
This schema is FINAL and will not change on Day 2 or Day 3.
All Gemini AI outputs must strictly conform to these models.
NO executable code is allowed from AI at any point.

Schema Version: 1.0.0
Locked Date: 2024-12-17
"""

from pydantic import BaseModel, Field, field_validator
from typing import Optional, List, Dict, Any
from enum import Enum
from datetime import datetime
import uuid
import re


# =============================================================================
# ENUMS - Action Types (FINAL)
# =============================================================================

class ActionType(str, Enum):
    """All supported action types. This list is FINAL."""
    
    # Navigation
    GOTO = "goto"
    
    # Interactions
    CLICK = "click"
    FILL = "fill"
    SELECT = "select"
    HOVER = "hover"
    SCROLL = "scroll"
    
    # Waits
    WAIT = "wait"
    WAIT_FOR_SELECTOR = "wait_for_selector"
    WAIT_FOR_NAVIGATION = "wait_for_navigation"
    
    # Assertions
    ASSERT_VISIBLE = "assert_visible"
    ASSERT_TEXT = "assert_text"
    ASSERT_URL = "assert_url"
    
    # Capture
    SCREENSHOT = "screenshot"


class ExecutionMode(str, Enum):
    """Execution modes based on confidence gating."""
    
    BLOCKED = "blocked"      # confidence < 0.5
    DRY_RUN = "dry_run"      # confidence >= 0.5 and < 0.7
    EXECUTE = "execute"       # confidence >= 0.7


class DryRunHighlightType(str, Enum):
    """Visual highlight types for dry-run mode."""
    
    CLICK_TARGET = "click_target"      # Red border
    FILL_TARGET = "fill_target"        # Blue border
    ASSERT_TARGET = "assert_target"    # Green border
    HOVER_TARGET = "hover_target"      # Yellow border


# =============================================================================
# ACTION MODEL (FINAL SCHEMA)
# =============================================================================

class Action(BaseModel):
    """
    Single action to be executed. This schema is FINAL.
    
    All fields are validated strictly. No code execution allowed.
    """
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: ActionType
    selector: Optional[str] = None
    value: Optional[str] = None
    timeout_ms: int = Field(default=5000, ge=100, le=60000)
    optional: bool = False
    description: str = ""
    fallback_selectors: List[str] = Field(default_factory=list)
    
    @field_validator('selector')
    @classmethod
    def validate_selector(cls, v: Optional[str]) -> Optional[str]:
        """Validate selector is safe and not code."""
        if v is None:
            return v
        
        # Block any code patterns
        code_patterns = [
            r'\bdef\b', r'\basync\b', r'\bawait\b', r'\bfunction\b',
            r'\bimport\b', r'\brequire\b', r'\beval\b', r'\bexec\b',
            r'=>', r'\bclass\b', r'\breturn\b', r'\blambda\b'
        ]
        
        for pattern in code_patterns:
            if re.search(pattern, v, re.IGNORECASE):
                raise ValueError(f"Selector contains forbidden code pattern: {pattern}")
        
        return v
    
    @field_validator('value')
    @classmethod
    def validate_value(cls, v: Optional[str]) -> Optional[str]:
        """Validate value is safe and not code."""
        if v is None:
            return v
        
        # Block code patterns in values too
        code_patterns = [
            r'<script', r'javascript:', r'eval\(', r'exec\('
        ]
        
        for pattern in code_patterns:
            if re.search(pattern, v, re.IGNORECASE):
                raise ValueError(f"Value contains forbidden pattern: {pattern}")
        
        return v

    class Config:
        use_enum_values = True


# =============================================================================
# PAGE READY CHECK MODEL (FINAL)
# =============================================================================

class PageReadyCheck(BaseModel):
    """
    Pre-execution check to ensure page is ready.
    Applied before main actions.
    """
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    type: str = Field(pattern=r'^(selector_exists|url_contains|title_contains|network_idle)$')
    value: str
    timeout_ms: int = Field(default=10000, ge=1000, le=30000)
    description: str = ""


# =============================================================================
# ACTION PLAN MODEL (FINAL - AI OUTPUT SCHEMA)
# =============================================================================

class ActionPlan(BaseModel):
    """
    Complete action plan from AI. This is the ONLY format AI can output.
    
    This schema is LOCKED and will not change on Day 2 or Day 3.
    Schema Version: 1.0.0
    """
    
    # Confidence score (0.0 to 1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    
    # Reasoning for the plan
    reasoning: str = ""
    
    # Pre-execution page ready checks
    page_ready_checks: List[PageReadyCheck] = Field(default_factory=list)
    
    # Main action sequence
    actions: List[Action]
    
    # Warnings about potential issues
    warnings: List[str] = Field(default_factory=list)
    
    # Authentication requirements
    requires_auth: bool = False
    auth_type: Optional[str] = None
    
    # Metadata
    schema_version: str = "1.0.0"
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    
    @field_validator('actions')
    @classmethod
    def validate_actions_not_empty(cls, v: List[Action]) -> List[Action]:
        """Ensure at least one action is provided."""
        if not v:
            raise ValueError("At least one action is required")
        return v

    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


# =============================================================================
# DRY RUN RESULT MODEL
# =============================================================================

class DryRunActionResult(BaseModel):
    """Result of a single action in dry-run mode."""
    
    action_id: str
    action_type: ActionType
    selector: Optional[str]
    intended_action: str  # Human-readable description
    element_found: bool
    element_visible: bool
    element_screenshot: Optional[str] = None  # Base64 screenshot
    highlight_applied: bool
    reason_if_blocked: Optional[str] = None


class DryRunResult(BaseModel):
    """Complete dry-run result with visual feedback."""
    
    execution_mode: ExecutionMode = ExecutionMode.DRY_RUN
    confidence: float
    block_reason: str
    
    # Visual feedback
    page_screenshot: str  # Base64 full page screenshot
    action_results: List[DryRunActionResult]
    highlighted_elements: int
    
    # Logging
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    recommendations: List[str] = Field(default_factory=list)


# =============================================================================
# CONFIDENCE GATING
# =============================================================================

CONFIDENCE_THRESHOLD_BLOCK = 0.5
CONFIDENCE_THRESHOLD_DRY_RUN = 0.7


def get_execution_mode(confidence: float) -> ExecutionMode:
    """
    Determine execution mode based on confidence score.
    
    - confidence < 0.5  → BLOCKED (no execution at all)
    - confidence >= 0.5 and < 0.7 → DRY_RUN (visual only)
    - confidence >= 0.7 → EXECUTE (full execution)
    """
    if confidence < CONFIDENCE_THRESHOLD_BLOCK:
        return ExecutionMode.BLOCKED
    elif confidence < CONFIDENCE_THRESHOLD_DRY_RUN:
        return ExecutionMode.DRY_RUN
    return ExecutionMode.EXECUTE


def get_block_reason(confidence: float, mode: ExecutionMode) -> str:
    """Get human-readable block/dry-run reason."""
    
    if mode == ExecutionMode.BLOCKED:
        return (
            f"Execution BLOCKED: Confidence score {confidence:.2f} is below "
            f"minimum threshold {CONFIDENCE_THRESHOLD_BLOCK}. "
            "The AI is not confident enough to safely execute these actions."
        )
    elif mode == ExecutionMode.DRY_RUN:
        return (
            f"Execution in DRY-RUN mode: Confidence score {confidence:.2f} is below "
            f"execution threshold {CONFIDENCE_THRESHOLD_DRY_RUN}. "
            "Showing intended actions without executing. No clicks or inputs will occur."
        )
    return ""


# =============================================================================
# SCHEMA VALIDATION HELPERS
# =============================================================================

def validate_ai_response(response_dict: Dict[str, Any]) -> ActionPlan:
    """
    Validate AI response strictly conforms to ActionPlan schema.
    Raises ValueError if invalid.
    """
    try:
        return ActionPlan(**response_dict)
    except Exception as e:
        raise ValueError(f"AI response does not conform to schema: {str(e)}")


def contains_code_patterns(text: str) -> bool:
    """Check if text contains executable code patterns."""
    
    code_patterns = [
        r'\bdef\s+\w+\s*\(',  # Python function
        r'\basync\s+def\b',    # Async function
        r'\bawait\s+',         # Await call
        r'\bfunction\s*\(',    # JS function
        r'\bimport\s+',        # Import statement
        r'\bfrom\s+\w+\s+import\b',  # From import
        r'\brequire\s*\(',     # Node require
        r'\beval\s*\(',        # Eval
        r'\bexec\s*\(',        # Exec
        r'=>',                  # Arrow function
        r'\bclass\s+\w+',      # Class definition
        r'```python',          # Code block
        r'```javascript',      # Code block
    ]
    
    for pattern in code_patterns:
        if re.search(pattern, text, re.IGNORECASE | re.MULTILINE):
            return True
    
    return False


# =============================================================================
# SCHEMA EXAMPLES (FOR AI PROMPTS)
# =============================================================================

ACTION_PLAN_EXAMPLE = {
    "confidence": 0.85,
    "reasoning": "Found login form with email and password fields",
    "page_ready_checks": [
        {
            "id": "check-1",
            "type": "selector_exists",
            "value": "form[action*=login]",
            "timeout_ms": 10000,
            "description": "Wait for login form to be present"
        }
    ],
    "actions": [
        {
            "id": "action-1",
            "type": "fill",
            "selector": "input[name='email']",
            "value": "${EMAIL}",
            "timeout_ms": 5000,
            "optional": False,
            "description": "Fill email field"
        },
        {
            "id": "action-2",
            "type": "fill",
            "selector": "input[name='password']",
            "value": "${PASSWORD}",
            "timeout_ms": 5000,
            "optional": False,
            "description": "Fill password field"
        },
        {
            "id": "action-3",
            "type": "click",
            "selector": "button[type='submit']",
            "timeout_ms": 5000,
            "optional": False,
            "description": "Click submit button"
        }
    ],
    "warnings": ["Password field detected - ensure secure handling"],
    "requires_auth": False,
    "schema_version": "1.0.0"
}
