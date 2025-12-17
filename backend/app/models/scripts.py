"""
Baseline and Task Script Models - Day 2
=======================================
Implements the two-layer script architecture:
1. BaselineScript - One per website, IMMUTABLE after creation
2. TaskScript - Per user request, references baseline

DOM hashing is used to detect changes (flagging only, no auto-fix).
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum
import uuid


# =============================================================================
# ENUMS
# =============================================================================

class BaselineStatus(str, Enum):
    """Status of a baseline script."""
    CREATING = "creating"
    ACTIVE = "active"
    STALE = "stale"  # DOM hash mismatch detected


class TaskScriptStatus(str, Enum):
    """Status of a task script."""
    DRAFT = "draft"
    VALIDATED = "validated"
    FAILED = "failed"
    DEPRECATED = "deprecated"


class DOMChangeStatus(str, Enum):
    """Status of DOM change detection."""
    UNCHANGED = "unchanged"
    CHANGED = "changed"
    UNKNOWN = "unknown"


# =============================================================================
# STABLE SELECTOR MODEL
# =============================================================================

class StableSelector(BaseModel):
    """
    A stable selector mapping for an element.
    Used in baselines to provide reliable element targeting.
    """
    
    element_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    purpose: str  # e.g., "login_button", "email_field", "submit_form"
    primary_selector: str
    fallback_selectors: List[str] = Field(default_factory=list)
    selector_type: str = "css"  # css, xpath, role, text
    element_tag: Optional[str] = None
    element_text: Optional[str] = None
    validated: bool = False
    last_validated_at: Optional[datetime] = None
    
    class Config:
        json_encoders = {datetime: lambda v: v.isoformat() if v else None}


# =============================================================================
# BASELINE SCRIPT MODEL
# =============================================================================

class BaselineScript(BaseModel):
    """
    Baseline script for a website.
    
    RULES:
    - ONE baseline per website only
    - IMMUTABLE after creation (never modified by task execution or self-healing)
    - Contains: navigation, page readiness, stable selectors
    - If DOM changes, marked as STALE but NOT modified
    """
    
    # Identity
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    website_id: str
    
    # Versioning (for tracking, not modification)
    version: int = 1
    
    # Status
    status: BaselineStatus = BaselineStatus.CREATING
    
    # DOM Hash - for change detection
    dom_hash: str
    
    # Page information
    url: str
    domain: str
    page_title: Optional[str] = None
    
    # Navigation actions (from Day 1 ActionPlan schema)
    navigation_actions: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Page readiness checks
    page_ready_checks: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Stable selectors (element purpose -> selector mapping)
    stable_selectors: Dict[str, StableSelector] = Field(default_factory=dict)
    
    # Common popups/modals to handle
    popup_handlers: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Metadata
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    # This field is set once and NEVER modified
    locked_at: Optional[datetime] = None
    
    # Change detection (set by Day 3 healing, but baseline itself is not modified)
    dom_change_detected: bool = False
    dom_change_detected_at: Optional[datetime] = None
    
    class Config:
        json_encoders = {datetime: lambda v: v.isoformat() if v else None}
    
    def lock(self):
        """Lock the baseline, making it immutable."""
        self.status = BaselineStatus.ACTIVE
        self.locked_at = datetime.utcnow()
    
    def is_locked(self) -> bool:
        """Check if baseline is locked."""
        return self.locked_at is not None
    
    def flag_stale(self):
        """Flag baseline as stale due to DOM change. Does NOT modify baseline content."""
        self.status = BaselineStatus.STALE
        self.dom_change_detected = True
        self.dom_change_detected_at = datetime.utcnow()


# =============================================================================
# TASK SCRIPT MODEL
# =============================================================================

class TaskScript(BaseModel):
    """
    Task script for a specific user request.
    
    RULES:
    - References a baseline_script_id (required)
    - Does NOT duplicate baseline logic
    - Can be deleted/recreated safely without affecting baseline
    - Contains only task-specific actions
    """
    
    # Identity
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    website_id: str
    baseline_script_id: str  # REQUIRED reference to baseline
    
    # Task information
    task_description: str
    task_hash: str  # Hash of task description for deduplication
    
    # Status
    status: TaskScriptStatus = TaskScriptStatus.DRAFT
    
    # Task-specific actions only (no navigation/setup)
    actions: List[Dict[str, Any]] = Field(default_factory=list)
    
    # Confidence and reasoning from AI
    confidence: float = 0.0
    reasoning: str = ""
    warnings: List[str] = Field(default_factory=list)
    
    # Execution statistics
    execution_count: int = 0
    success_count: int = 0
    failure_count: int = 0
    
    @property
    def success_rate(self) -> float:
        if self.execution_count == 0:
            return 0.0
        return self.success_count / self.execution_count
    
    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_executed_at: Optional[datetime] = None
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    class Config:
        json_encoders = {datetime: lambda v: v.isoformat() if v else None}


# =============================================================================
# EXECUTION RECORD (Extended for Day 2)
# =============================================================================

class ExecutionRecord(BaseModel):
    """
    Extended execution record for Day 2.
    Tracks both baseline and task script usage.
    """
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    
    # Website reference
    website_id: str
    
    # Script references
    baseline_script_id: str
    task_script_id: str
    
    # Task information
    task_description: str
    
    # DOM change detection
    dom_hash_at_execution: str
    dom_change_status: DOMChangeStatus = DOMChangeStatus.UNKNOWN
    dom_changed_from_baseline: bool = False
    
    # Execution details
    execution_mode: str  # blocked, dry_run, execute
    confidence: float
    
    # Status
    status: str = "running"
    
    # Timing
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    
    # Results
    baseline_executed: bool = False
    task_executed: bool = False
    success: bool = False
    error_message: Optional[str] = None
    
    # For Day 3: Healing tracking (placeholder, not implemented yet)
    healing_required: bool = False
    healing_reason: Optional[str] = None
    
    class Config:
        json_encoders = {datetime: lambda v: v.isoformat() if v else None}


# =============================================================================
# DOM HASH RESULT
# =============================================================================

class DOMHashResult(BaseModel):
    """Result of DOM hash comparison."""
    
    current_hash: str
    baseline_hash: str
    matches: bool
    change_status: DOMChangeStatus
    
    # If changed, what kind of change (for Day 3)
    change_severity: Optional[str] = None  # "minor", "major", "critical"
    change_details: Optional[str] = None


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def generate_task_hash(task_description: str) -> str:
    """Generate a hash for task description to detect duplicates."""
    import hashlib
    normalized = task_description.lower().strip()
    return hashlib.sha256(normalized.encode()).hexdigest()[:16]
