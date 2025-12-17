"""
Day 3 Validation Tests
======================
Tests for surgical self-healing:
- Selector-only healing
- Failure classification
- Max 3 attempts
- Confidence gating (0.7)
- Full audit logging
"""

import pytest
from datetime import datetime

from app.models.healing import (
    FailureType, HealingAttempt, HealingResult, SelectorRepairResponse,
    classify_failure, is_healable_failure, should_apply_healing,
    HEALING_MAX_ATTEMPTS, HEALING_MIN_CONFIDENCE, HEALABLE_FAILURES
)


class TestFailureClassification:
    """Test failure type classification."""
    
    def test_selector_not_found(self):
        """Test selector not found is classified correctly."""
        errors = [
            "Element not found: button#submit",
            "Unable to find element with selector",
            "No element found for locator",
            "Locator resolved to hidden element",
        ]
        for error in errors:
            failure = classify_failure(error)
            assert failure in HEALABLE_FAILURES, f"'{error}' should be healable"
    
    def test_timeout_is_healable(self):
        """Test timeout is classified as healable."""
        errors = [
            "Timeout 30000ms exceeded",
            "Timed out waiting for selector",
            "Timeout exceeded while waiting",
        ]
        for error in errors:
            failure = classify_failure(error)
            assert failure in HEALABLE_FAILURES, f"'{error}' should be healable"
    
    def test_network_error_not_healable(self):
        """Test network errors are NOT healable."""
        errors = [
            "Network error: connection refused",
            "DNS resolution failed",
            "ERR_CONNECTION_REFUSED",
        ]
        for error in errors:
            failure = classify_failure(error)
            assert failure not in HEALABLE_FAILURES, f"'{error}' should NOT be healable"
            assert failure == FailureType.NETWORK_ERROR
    
    def test_page_load_not_healable(self):
        """Test page load errors are NOT healable."""
        errors = [
            "Page crashed",
            "Navigation failed",
            "net::ERR_ABORTED",
        ]
        for error in errors:
            failure = classify_failure(error)
            assert failure not in HEALABLE_FAILURES, f"'{error}' should NOT be healable"
    
    def test_assertion_not_healable(self):
        """Test assertion failures are NOT healable."""
        errors = [
            "Assertion failed: expected 'Login' but got 'Home'",
            "Assert visible failed",
            "Text mismatch",
        ]
        for error in errors:
            failure = classify_failure(error)
            assert failure not in HEALABLE_FAILURES, f"'{error}' should NOT be healable"
    
    def test_is_healable_helper(self):
        """Test is_healable_failure helper function."""
        assert is_healable_failure(FailureType.SELECTOR_NOT_FOUND) is True
        assert is_healable_failure(FailureType.SELECTOR_TIMEOUT) is True
        assert is_healable_failure(FailureType.NETWORK_ERROR) is False
        assert is_healable_failure(FailureType.PAGE_LOAD_ERROR) is False


class TestHealingAttemptLimit:
    """Test max 3 attempts enforcement."""
    
    def test_max_attempts_constant(self):
        """Verify max attempts is 3."""
        assert HEALING_MAX_ATTEMPTS == 3
    
    def test_healing_result_can_attempt(self):
        """Test can_attempt correctly limits to 3."""
        result = HealingResult(
            execution_id="exec-1",
            task_script_id="task-1"
        )
        
        assert result.can_attempt() is True  # 0 attempts
        
        result.total_attempts = 1
        assert result.can_attempt() is True  # 1 attempt
        
        result.total_attempts = 2
        assert result.can_attempt() is True  # 2 attempts
        
        result.total_attempts = 3
        assert result.can_attempt() is False  # Max reached
        
        result.total_attempts = 4
        assert result.can_attempt() is False  # Exceeded
    
    def test_add_attempt_increments(self):
        """Test add_attempt increments counter."""
        result = HealingResult(
            execution_id="exec-1",
            task_script_id="task-1"
        )
        
        attempt = HealingAttempt(
            action_id="action-1",
            action_type="click",
            failure_type=FailureType.SELECTOR_NOT_FOUND,
            error_message="Not found",
            old_selector="button.old",
            dom_hash_before="hash1"
        )
        
        assert result.total_attempts == 0
        result.add_attempt(attempt)
        assert result.total_attempts == 1


class TestConfidenceGating:
    """Test confidence < 0.7 rejection."""
    
    def test_min_confidence_constant(self):
        """Verify min confidence is 0.7."""
        assert HEALING_MIN_CONFIDENCE == 0.7
    
    def test_should_apply_below_threshold(self):
        """Test confidence < 0.7 is rejected."""
        assert should_apply_healing(0.0) is False
        assert should_apply_healing(0.3) is False
        assert should_apply_healing(0.5) is False
        assert should_apply_healing(0.69) is False
    
    def test_should_apply_at_threshold(self):
        """Test confidence >= 0.7 is accepted."""
        assert should_apply_healing(0.7) is True
        assert should_apply_healing(0.75) is True
        assert should_apply_healing(0.9) is True
        assert should_apply_healing(1.0) is True


class TestHealingAttemptLogging:
    """Test healing attempt logging fields."""
    
    def test_attempt_has_required_fields(self):
        """Test attempt logs all required fields."""
        attempt = HealingAttempt(
            action_id="action-1",
            action_type="click",
            failure_type=FailureType.SELECTOR_NOT_FOUND,
            error_message="Element not found",
            old_selector="button#old",
            new_selector="button#new",
            dom_hash_before="hash-before",
            dom_hash_after="hash-after",
            repair_confidence=0.85,
            applied=True,
            validated=True,
            success=True
        )
        
        # Verify all required fields are present
        data = attempt.model_dump()
        
        assert "old_selector" in data
        assert "new_selector" in data
        assert "repair_confidence" in data
        assert "dom_hash_before" in data
        assert "dom_hash_after" in data
        assert "applied" in data
        assert "success" in data
        assert "timestamp" in data
    
    def test_rejection_reason_logged(self):
        """Test rejection reason is logged when not applied."""
        attempt = HealingAttempt(
            action_id="action-1",
            action_type="click",
            failure_type=FailureType.SELECTOR_NOT_FOUND,
            error_message="Not found",
            old_selector="button.old",
            dom_hash_before="hash1",
            repair_confidence=0.5,
            applied=False,
            rejection_reason="Confidence 0.50 below threshold 0.70"
        )
        
        assert attempt.applied is False
        assert "0.50" in attempt.rejection_reason
        assert "threshold" in attempt.rejection_reason.lower()


class TestSelectorRepairResponse:
    """Test AI repair response schema."""
    
    def test_valid_response(self):
        """Test valid repair response is accepted."""
        response = SelectorRepairResponse(
            old_selector="button.old",
            new_selector="button.new",
            confidence=0.85,
            reasoning="Class name changed",
            fallback_selectors=["button[data-testid='submit']"]
        )
        
        assert response.old_selector == "button.old"
        assert response.new_selector == "button.new"
        assert response.confidence == 0.85
    
    def test_confidence_bounds(self):
        """Test confidence must be 0.0 to 1.0."""
        with pytest.raises(ValueError):
            SelectorRepairResponse(
                old_selector="a",
                new_selector="b",
                confidence=1.5  # Invalid
            )
        
        with pytest.raises(ValueError):
            SelectorRepairResponse(
                old_selector="a",
                new_selector="b",
                confidence=-0.1  # Invalid
            )


class TestHealingResult:
    """Test healing result model."""
    
    def test_mark_complete_success(self):
        """Test mark_complete sets correct state on success."""
        result = HealingResult(
            execution_id="exec-1",
            task_script_id="task-1"
        )
        
        result.mark_complete(True)
        
        assert result.healed is True
        assert result.final_status == "healed"
        assert result.completed_at is not None
    
    def test_mark_complete_failure(self):
        """Test mark_complete sets correct state on failure."""
        result = HealingResult(
            execution_id="exec-1",
            task_script_id="task-1"
        )
        
        result.mark_complete(False)
        
        assert result.healed is False
        assert result.final_status == "failed"
    
    def test_mark_aborted(self):
        """Test mark_aborted for non-healable failures."""
        result = HealingResult(
            execution_id="exec-1",
            task_script_id="task-1"
        )
        
        result.mark_aborted("Network error - not healable")
        
        assert result.healed is False
        assert result.final_status == "aborted"


# =============================================================================
# INTEGRATION TEST SCENARIOS
# =============================================================================

INTEGRATION_TEST_SCENARIOS = """
## Integration Test Scenarios for Day 3

### Scenario 1: Broken Selector Fixed Without Re-crawl
1. Create baseline for website
2. Website changes button class from .btn-primary to .btn-action
3. Execute task that clicks button
4. Verify: Selector fails
5. Healing triggered, Gemini returns new selector with confidence 0.85
6. Verify: New selector applied to task script
7. Verify: Baseline script UNCHANGED
8. Verify: Task succeeds on retry

### Scenario 2: Max 3 Attempts Enforced
1. Set up a scenario where healing always fails
2. Execute task
3. Verify: Exactly 3 healing attempts made
4. Verify: No 4th attempt
5. Verify: Execution marked as failed
6. Verify: All 3 attempts logged

### Scenario 3: Confidence < 0.7 Not Applied
1. Execute task with failing selector
2. Gemini returns repair with confidence 0.5
3. Verify: Healing NOT applied
4. Verify: rejection_reason contains "confidence"
5. Verify: Task falls back to error state

### Scenario 4: Non-Healable Failure Not Attempted
1. Execute task that causes network error
2. Verify: No healing attempted
3. Verify: failure_type = "network_error"
4. Verify: Execution marked as failed immediately

### Scenario 5: Full Audit Trail
1. Execute task with selector failure
2. Healing succeeds on 2nd attempt
3. GET /execute/healing/{execution_id}
4. Verify: healing_history contains:
   - Attempt 1: failed, with old_selector, new_selector, confidence, rejection_reason
   - Attempt 2: success, with old_selector, new_selector, confidence
5. Verify: DOM hashes logged for both attempts
"""


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
