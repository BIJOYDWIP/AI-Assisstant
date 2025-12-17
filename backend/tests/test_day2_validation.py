"""
Day 2 Validation Tests
======================
Tests for baseline/task script architecture:
- One baseline per website
- Baseline immutability
- Task script references baseline
- DOM change detection (flag only)
"""

import pytest
import hashlib
from datetime import datetime

from app.models.scripts import (
    BaselineScript, BaselineStatus,
    TaskScript, TaskScriptStatus,
    StableSelector, DOMHashResult, DOMChangeStatus,
    generate_task_hash
)


class TestBaselineScript:
    """Test baseline script model and constraints."""
    
    def test_baseline_creation(self):
        """Test baseline can be created with required fields."""
        baseline = BaselineScript(
            website_id="test-website-id",
            dom_hash="abc123hash",
            url="https://example.com",
            domain="example.com"
        )
        assert baseline.website_id == "test-website-id"
        assert baseline.status == BaselineStatus.CREATING
        assert baseline.version == 1
    
    def test_baseline_lock(self):
        """Test baseline locking makes it immutable."""
        baseline = BaselineScript(
            website_id="test",
            dom_hash="hash",
            url="https://test.com",
            domain="test.com"
        )
        
        assert not baseline.is_locked()
        
        baseline.lock()
        
        assert baseline.is_locked()
        assert baseline.status == BaselineStatus.ACTIVE
        assert baseline.locked_at is not None
    
    def test_baseline_stale_flagging(self):
        """Test baseline can be flagged as stale without modification."""
        baseline = BaselineScript(
            website_id="test",
            dom_hash="original_hash",
            url="https://test.com",
            domain="test.com"
        )
        baseline.lock()
        
        # Original values
        original_hash = baseline.dom_hash
        original_selectors = baseline.stable_selectors.copy()
        
        # Flag as stale
        baseline.flag_stale()
        
        # Verify status changed but content unchanged
        assert baseline.status == BaselineStatus.STALE
        assert baseline.dom_change_detected is True
        assert baseline.dom_hash == original_hash  # Hash NOT modified
        assert baseline.stable_selectors == original_selectors  # Selectors NOT modified
    
    def test_baseline_immutable_after_lock(self):
        """Test baseline content should not be modified after locking."""
        baseline = BaselineScript(
            website_id="test",
            dom_hash="hash123",
            url="https://test.com",
            domain="test.com",
            stable_selectors={
                "login_button": StableSelector(
                    purpose="login_button",
                    primary_selector="button#login"
                )
            }
        )
        baseline.lock()
        
        # These should remain unchanged
        assert baseline.dom_hash == "hash123"
        assert "login_button" in baseline.stable_selectors
        
        # NOTE: Python doesn't enforce immutability at runtime,
        # but the service layer should never modify locked baselines


class TestTaskScript:
    """Test task script model."""
    
    def test_task_script_requires_baseline(self):
        """Test task script must reference a baseline."""
        task = TaskScript(
            website_id="website-1",
            baseline_script_id="baseline-1",  # Required
            task_description="Click the login button",
            task_hash=generate_task_hash("Click the login button")
        )
        
        assert task.baseline_script_id == "baseline-1"
        assert task.status == TaskScriptStatus.DRAFT
    
    def test_task_hash_consistency(self):
        """Test same task description produces same hash."""
        task1 = "Click the login button"
        task2 = "Click the login button"
        task3 = "  Click the login button  "  # With whitespace
        
        hash1 = generate_task_hash(task1)
        hash2 = generate_task_hash(task2)
        hash3 = generate_task_hash(task3)
        
        assert hash1 == hash2
        assert hash2 == hash3  # Normalized
    
    def test_task_hash_different_for_different_tasks(self):
        """Test different tasks produce different hashes."""
        hash1 = generate_task_hash("Click login button")
        hash2 = generate_task_hash("Fill email field")
        
        assert hash1 != hash2
    
    def test_task_script_success_rate(self):
        """Test success rate calculation."""
        task = TaskScript(
            website_id="w1",
            baseline_script_id="b1",
            task_description="test",
            task_hash="hash",
            execution_count=10,
            success_count=8,
            failure_count=2
        )
        
        assert task.success_rate == 0.8
    
    def test_task_script_zero_executions(self):
        """Test success rate with zero executions."""
        task = TaskScript(
            website_id="w1",
            baseline_script_id="b1",
            task_description="test",
            task_hash="hash"
        )
        
        assert task.success_rate == 0.0


class TestDOMHashing:
    """Test DOM change detection."""
    
    def test_dom_hash_result_matches(self):
        """Test matching hashes produce correct result."""
        result = DOMHashResult(
            current_hash="abc123",
            baseline_hash="abc123",
            matches=True,
            change_status=DOMChangeStatus.UNCHANGED
        )
        
        assert result.matches is True
        assert result.change_status == DOMChangeStatus.UNCHANGED
    
    def test_dom_hash_result_changed(self):
        """Test different hashes produce change result."""
        result = DOMHashResult(
            current_hash="abc123",
            baseline_hash="xyz789",
            matches=False,
            change_status=DOMChangeStatus.CHANGED
        )
        
        assert result.matches is False
        assert result.change_status == DOMChangeStatus.CHANGED


class TestStableSelector:
    """Test stable selector model."""
    
    def test_selector_creation(self):
        """Test selector with fallbacks."""
        selector = StableSelector(
            purpose="email_field",
            primary_selector="input[name='email']",
            fallback_selectors=[
                "input[type='email']",
                "#email",
                "[data-testid='email-input']"
            ],
            selector_type="css"
        )
        
        assert selector.purpose == "email_field"
        assert len(selector.fallback_selectors) == 3
    
    def test_selector_validation_tracking(self):
        """Test selector validation state."""
        selector = StableSelector(
            purpose="button",
            primary_selector="button.submit"
        )
        
        assert selector.validated is False
        
        # Simulate validation
        selector.validated = True
        selector.last_validated_at = datetime.utcnow()
        
        assert selector.validated is True


# =============================================================================
# INTEGRATION TEST SCENARIOS
# =============================================================================

INTEGRATION_TEST_SCENARIOS = """
## Integration Test Scenarios for Day 2

### Scenario 1: Same Website Multiple Tasks
1. Create baseline for website A
2. Execute task 1 → creates task script 1 (references baseline)
3. Execute task 2 → creates task script 2 (references SAME baseline)
4. Verify: Only 1 baseline exists for website A
5. Verify: Both task scripts reference the same baseline_script_id

### Scenario 2: Delete Task Script, Baseline Unchanged
1. Create baseline for website B
2. Execute task → creates task script
3. Note baseline_script_id
4. Delete task script via DELETE /execute/scripts/{id}
5. Verify: Baseline still exists
6. Verify: GET /execute/baseline/{website_id} returns baseline

### Scenario 3: DOM Change Detection
1. Create baseline for website C (stores dom_hash)
2. Modify webpage content (simulate DOM change)
3. Execute task
4. Verify: dom_changed = true in response
5. Verify: Baseline status = "stale"
6. Verify: NO automatic fixing (Day 3 will handle)

### Scenario 4: Task Script Reuse
1. Create baseline for website D
2. Execute task "Click login"
3. Execute same task "Click login" again
4. Verify: Same task_script_id returned (not recreated)
5. Verify: execution_count incremented

### Scenario 5: Baseline Never Modified by Task
1. Create baseline for website E
2. Note baseline.stable_selectors
3. Execute task that fails
4. Verify: baseline.stable_selectors unchanged
5. Verify: healing_required = true (for Day 3)
"""


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
