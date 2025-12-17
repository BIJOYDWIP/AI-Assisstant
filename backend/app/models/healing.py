"""
Healing Models - Day 3
======================
Models for surgical self-healing of selectors.

RULES:
- Healing modifies SELECTORS ONLY
- No new actions may be added
- No action order may be changed
- Baseline script remains IMMUTABLE
- Max 3 healing attempts per task
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum
import uuid


# =============================================================================
# FAILURE CLASSIFICATION
# =============================================================================

class FailureType(str, Enum):
    """
    Classification of execution failures.
    
    HEALABLE failures (selector issues):
    - SELECTOR_NOT_FOUND
    - SELECTOR_TIMEOUT
    - ELEMENT_NOT_VISIBLE
    - ELEMENT_NOT_INTERACTABLE
    
    NON-HEALABLE failures (do not attempt repair):
    - NETWORK_ERROR
    - PAGE_LOAD_ERROR
    - ASSERTION_FAILED
    - INVALID_INPUT
    - UNKNOWN
    """
    
    # Healable - selector issues
    SELECTOR_NOT_FOUND = "selector_not_found"
    SELECTOR_TIMEOUT = "selector_timeout"
    ELEMENT_NOT_VISIBLE = "element_not_visible"
    ELEMENT_NOT_INTERACTABLE = "element_not_interactable"
    
    # Non-healable - do not attempt repair
    NETWORK_ERROR = "network_error"
    PAGE_LOAD_ERROR = "page_load_error"
    ASSERTION_FAILED = "assertion_failed"
    INVALID_INPUT = "invalid_input"
    AUTHENTICATION_REQUIRED = "authentication_required"
    UNKNOWN = "unknown"


# Healable failure types
HEALABLE_FAILURES = {
    FailureType.SELECTOR_NOT_FOUND,
    FailureType.SELECTOR_TIMEOUT,
    FailureType.ELEMENT_NOT_VISIBLE,
    FailureType.ELEMENT_NOT_INTERACTABLE,
}


def is_healable_failure(failure_type: FailureType) -> bool:
    """Check if a failure type is healable."""
    return failure_type in HEALABLE_FAILURES


def classify_failure(error_message: str) -> FailureType:
    """
    Classify an error message into a failure type.
    Used to determine if healing should be attempted.
    """
    
    error_lower = error_message.lower()
    
    # Selector not found patterns
    if any(p in error_lower for p in [
        "no element found",
        "unable to find",
        "element not found",
        "could not find",
        "locator resolved to",
        "waiting for locator",
        "strict mode violation"
    ]):
        return FailureType.SELECTOR_NOT_FOUND
    
    # Timeout patterns
    if any(p in error_lower for p in [
        "timeout",
        "exceeded",
        "timed out"
    ]):
        return FailureType.SELECTOR_TIMEOUT
    
    # Element not visible
    if any(p in error_lower for p in [
        "not visible",
        "hidden",
        "display: none",
        "visibility: hidden"
    ]):
        return FailureType.ELEMENT_NOT_VISIBLE
    
    # Element not interactable
    if any(p in error_lower for p in [
        "not interactable",
        "intercepted",
        "covered by",
        "pointer-events: none"
    ]):
        return FailureType.ELEMENT_NOT_INTERACTABLE
    
    # Network errors - NOT healable
    if any(p in error_lower for p in [
        "network",
        "connection refused",
        "dns",
        "unreachable",
        "err_connection"
    ]):
        return FailureType.NETWORK_ERROR
    
    # Page load errors - NOT healable
    if any(p in error_lower for p in [
        "page crashed",
        "navigation failed",
        "net::err",
        "failed to load"
    ]):
        return FailureType.PAGE_LOAD_ERROR
    
    # Assertion failures - NOT healable
    if any(p in error_lower for p in [
        "assertion",
        "assert",
        "expected",
        "mismatch"
    ]):
        return FailureType.ASSERTION_FAILED
    
    # Invalid input - NOT healable
    if any(p in error_lower for p in [
        "invalid input",
        "validation error",
        "required field"
    ]):
        return FailureType.INVALID_INPUT
    
    return FailureType.UNKNOWN


# =============================================================================
# HEALING ATTEMPT MODEL
# =============================================================================

class HealingAttempt(BaseModel):
    """
    Record of a single healing attempt.
    
    Logged for every attempt, successful or not.
    """
    
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    
    # Timing
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    
    # Failure context
    action_id: str
    action_type: str
    failure_type: FailureType
    error_message: str
    
    # Selector information
    old_selector: str
    new_selector: Optional[str] = None
    
    # DOM context
    dom_hash_before: str
    dom_hash_after: Optional[str] = None
    dom_fragment_old: Optional[str] = None
    dom_fragment_new: Optional[str] = None
    
    # AI repair result
    repair_confidence: float = 0.0
    repair_reasoning: Optional[str] = None
    
    # Outcome
    applied: bool = False  # Was the fix applied?
    validated: bool = False  # Was the new selector validated before use?
    success: bool = False  # Did the task succeed after healing?
    
    # Why not applied (if applicable)
    rejection_reason: Optional[str] = None
    
    class Config:
        json_encoders = {datetime: lambda v: v.isoformat()}


class HealingResult(BaseModel):
    """
    Complete result of a healing session (up to 3 attempts).
    """
    
    execution_id: str
    task_script_id: str
    
    # Attempt tracking
    total_attempts: int = 0
    max_attempts: int = 3
    
    # Individual attempts
    attempts: List[HealingAttempt] = Field(default_factory=list)
    
    # Final outcome
    healed: bool = False
    final_status: str = "pending"  # pending, healed, failed, aborted
    
    # Summary
    selectors_fixed: int = 0
    selectors_failed: int = 0
    
    # Timing
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    
    def add_attempt(self, attempt: HealingAttempt):
        """Add a healing attempt to the record."""
        self.attempts.append(attempt)
        self.total_attempts += 1
        
        if attempt.success:
            self.selectors_fixed += 1
        else:
            self.selectors_failed += 1
    
    def can_attempt(self) -> bool:
        """Check if more attempts are allowed."""
        return self.total_attempts < self.max_attempts
    
    def mark_complete(self, success: bool):
        """Mark healing as complete."""
        self.healed = success
        self.final_status = "healed" if success else "failed"
        self.completed_at = datetime.utcnow()
    
    def mark_aborted(self, reason: str):
        """Mark healing as aborted (non-healable failure)."""
        self.healed = False
        self.final_status = "aborted"
        self.completed_at = datetime.utcnow()
        
        # Add a note about why it was aborted
        if self.attempts:
            self.attempts[-1].rejection_reason = reason


# =============================================================================
# GEMINI REPAIR RESPONSE SCHEMA
# =============================================================================

class SelectorRepairResponse(BaseModel):
    """
    Expected JSON response from Gemini for selector repair.
    
    Gemini MUST return exactly this format:
    {
      "old_selector": "original selector",
      "new_selector": "fixed selector",
      "confidence": 0.85,
      "reasoning": "why this fix should work",
      "fallback_selectors": ["alt1", "alt2"]
    }
    """
    
    old_selector: str
    new_selector: str
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning: str = ""
    fallback_selectors: List[str] = Field(default_factory=list)


# =============================================================================
# HEALING CONFIGURATION
# =============================================================================

HEALING_MAX_ATTEMPTS = 3
HEALING_MIN_CONFIDENCE = 0.7  # Don't apply if confidence < 0.7


def should_apply_healing(confidence: float) -> bool:
    """
    Check if healing should be applied based on confidence.
    
    If confidence < 0.7, healing is NOT applied.
    Falls back to dry-run and surfaces error.
    """
    return confidence >= HEALING_MIN_CONFIDENCE
