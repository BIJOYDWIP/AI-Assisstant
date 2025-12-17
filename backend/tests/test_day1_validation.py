"""
Day 1 Validation Tests
======================
Tests for the hardened Day 1 implementation:
- JSON-only AI output
- Schema validation
- Confidence gating
- Safe action executor
"""

import pytest
from app.models.actions import (
    Action, ActionType, ActionPlan, PageReadyCheck,
    ExecutionMode, get_execution_mode, get_block_reason,
    validate_ai_response, contains_code_patterns,
    CONFIDENCE_THRESHOLD_BLOCK, CONFIDENCE_THRESHOLD_DRY_RUN
)


class TestActionSchema:
    """Test the locked action schema."""
    
    def test_action_types_complete(self):
        """Verify all required action types exist."""
        required_types = [
            "goto", "click", "fill", "select", "hover", "scroll",
            "wait", "wait_for_selector", "wait_for_navigation",
            "assert_visible", "assert_text", "assert_url", "screenshot"
        ]
        for t in required_types:
            assert t in [e.value for e in ActionType], f"Missing action type: {t}"
    
    def test_action_validation(self):
        """Test action model validation."""
        action = Action(
            type=ActionType.CLICK,
            selector="button[type=submit]",
            timeout_ms=5000
        )
        assert action.id is not None
        assert action.type == ActionType.CLICK
        assert action.optional is False
    
    def test_action_rejects_code_in_selector(self):
        """Test that code patterns in selectors are rejected."""
        with pytest.raises(ValueError, match="forbidden code pattern"):
            Action(
                type=ActionType.CLICK,
                selector="async def hack(): pass"
            )
    
    def test_action_rejects_code_in_value(self):
        """Test that dangerous patterns in values are rejected."""
        with pytest.raises(ValueError, match="forbidden pattern"):
            Action(
                type=ActionType.FILL,
                selector="input",
                value="<script>alert('xss')</script>"
            )
    
    def test_action_plan_requires_actions(self):
        """Test that action plan requires at least one action."""
        with pytest.raises(ValueError):
            ActionPlan(
                confidence=0.8,
                actions=[],
                schema_version="1.0.0"
            )
    
    def test_action_plan_confidence_bounds(self):
        """Test confidence must be 0.0 to 1.0."""
        with pytest.raises(ValueError):
            ActionPlan(
                confidence=1.5,
                actions=[Action(type=ActionType.CLICK, selector="button")],
                schema_version="1.0.0"
            )


class TestConfidenceGating:
    """Test confidence thresholds and execution modes."""
    
    def test_blocked_mode(self):
        """Test confidence < 0.5 returns BLOCKED."""
        assert get_execution_mode(0.0) == ExecutionMode.BLOCKED
        assert get_execution_mode(0.3) == ExecutionMode.BLOCKED
        assert get_execution_mode(0.49) == ExecutionMode.BLOCKED
    
    def test_dry_run_mode(self):
        """Test 0.5 <= confidence < 0.7 returns DRY_RUN."""
        assert get_execution_mode(0.5) == ExecutionMode.DRY_RUN
        assert get_execution_mode(0.6) == ExecutionMode.DRY_RUN
        assert get_execution_mode(0.69) == ExecutionMode.DRY_RUN
    
    def test_execute_mode(self):
        """Test confidence >= 0.7 returns EXECUTE."""
        assert get_execution_mode(0.7) == ExecutionMode.EXECUTE
        assert get_execution_mode(0.85) == ExecutionMode.EXECUTE
        assert get_execution_mode(1.0) == ExecutionMode.EXECUTE
    
    def test_block_reason_includes_confidence(self):
        """Test block reason includes confidence score."""
        reason = get_block_reason(0.3, ExecutionMode.BLOCKED)
        assert "0.30" in reason
        assert "BLOCKED" in reason
    
    def test_dry_run_reason_includes_threshold(self):
        """Test dry-run reason includes threshold."""
        reason = get_block_reason(0.6, ExecutionMode.DRY_RUN)
        assert "DRY-RUN" in reason
        assert str(CONFIDENCE_THRESHOLD_DRY_RUN) in reason


class TestCodePatternDetection:
    """Test that code patterns are correctly detected."""
    
    def test_detects_python_function(self):
        """Test detection of Python function definition."""
        assert contains_code_patterns("def my_function():") is True
        assert contains_code_patterns("async def task():") is True
    
    def test_detects_await(self):
        """Test detection of await keyword."""
        assert contains_code_patterns("await page.click()") is True
    
    def test_detects_import(self):
        """Test detection of import statements."""
        assert contains_code_patterns("import os") is True
        assert contains_code_patterns("from playwright import sync_playwright") is True
    
    def test_detects_arrow_function(self):
        """Test detection of arrow functions."""
        assert contains_code_patterns("() => {}") is True
    
    def test_detects_code_blocks(self):
        """Test detection of markdown code blocks."""
        assert contains_code_patterns("```python\ncode\n```") is True
    
    def test_allows_normal_text(self):
        """Test that normal text passes."""
        assert contains_code_patterns("Click the login button") is False
        assert contains_code_patterns('{"type": "click"}') is False


class TestSchemaValidation:
    """Test AI response schema validation."""
    
    def test_valid_response_passes(self):
        """Test valid response is accepted."""
        response = {
            "confidence": 0.85,
            "reasoning": "Test plan",
            "page_ready_checks": [],
            "actions": [
                {
                    "id": "1",
                    "type": "click",
                    "selector": "button",
                    "timeout_ms": 5000,
                    "optional": False
                }
            ],
            "warnings": [],
            "schema_version": "1.0.0"
        }
        plan = validate_ai_response(response)
        assert plan.confidence == 0.85
        assert len(plan.actions) == 1
    
    def test_invalid_response_raises(self):
        """Test invalid response raises ValueError."""
        with pytest.raises(ValueError):
            validate_ai_response({"invalid": "schema"})
    
    def test_missing_actions_raises(self):
        """Test missing actions raises error."""
        with pytest.raises(ValueError):
            validate_ai_response({
                "confidence": 0.5,
                "actions": []
            })


class TestPageReadyChecks:
    """Test page ready check validation."""
    
    def test_valid_check_types(self):
        """Test valid check types are accepted."""
        valid_types = ["selector_exists", "url_contains", "title_contains", "network_idle"]
        for check_type in valid_types:
            check = PageReadyCheck(
                type=check_type,
                value="test",
                timeout_ms=5000
            )
            assert check.type == check_type
    
    def test_invalid_check_type_raises(self):
        """Test invalid check type raises error."""
        with pytest.raises(ValueError):
            PageReadyCheck(
                type="invalid_type",
                value="test"
            )


# =============================================================================
# MANUAL TEST CASES (for integration testing)
# =============================================================================

MANUAL_TEST_CASES = """
## Manual Test Cases for Day 1

### Test 1: AI Returns JSON Only
1. Call POST /execute/task with a simple task
2. Check execution log for AI response
3. PASS: Response contains only JSON, no code patterns

### Test 2: Confidence < 0.5 Blocks Execution
1. Call POST /execute/task with ambiguous task: "do something"
2. PASS: Returns HTTP 403 with block_reason

### Test 3: Confidence < 0.7 Shows Visual Dry-Run
1. Call POST /execute/task with moderate task
2. PASS: Returns dry_run response with:
   - page_screenshot (base64)
   - highlighted_elements > 0
   - action_previews list
   - recommendations list

### Test 4: Action Executor Has No exec/eval
1. Grep action_executor.py for "exec(" and "eval("
2. PASS: No matches found

### Test 5: Schema Validation Rejects Bad Response
1. Mock AI to return {"script": "...code..."}
2. Call POST /execute/task
3. PASS: Returns HTTP 422 with validation error
"""


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
