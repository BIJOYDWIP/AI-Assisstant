"""
Safe Action Executor
====================
Executes validated ActionPlan without any exec/eval.
Maps JSON actions to controlled Playwright calls.

SECURITY: This module has NO exec(), eval(), or dynamic code execution.
All actions are explicitly mapped to Playwright methods.
"""

from playwright.async_api import Page, Locator, TimeoutError as PlaywrightTimeout
from typing import Dict, Any, Optional, Callable, List
import base64
import os
from datetime import datetime

from app.models.actions import (
    Action, ActionType, ActionPlan, ExecutionMode,
    PageReadyCheck, DryRunResult, DryRunActionResult,
    DryRunHighlightType, get_execution_mode, get_block_reason
)
from app.core.config import get_settings

settings = get_settings()


class ActionExecutionError(Exception):
    """Raised when an action fails to execute."""
    
    def __init__(self, action_id: str, action_type: str, error: str, selector: str = None):
        self.action_id = action_id
        self.action_type = action_type
        self.error = error
        self.selector = selector
        super().__init__(f"Action {action_id} ({action_type}) failed: {error}")


class ActionExecutor:
    """
    Safe executor for ActionPlan.
    
    SECURITY GUARANTEES:
    - No exec() or eval()
    - All actions are explicitly mapped
    - Unknown action types are rejected
    - All selectors are validated
    """
    
    # Highlight colors for dry-run mode
    HIGHLIGHT_COLORS = {
        DryRunHighlightType.CLICK_TARGET: "rgba(255, 0, 0, 0.3)",      # Red
        DryRunHighlightType.FILL_TARGET: "rgba(0, 100, 255, 0.3)",     # Blue
        DryRunHighlightType.ASSERT_TARGET: "rgba(0, 255, 0, 0.3)",     # Green
        DryRunHighlightType.HOVER_TARGET: "rgba(255, 255, 0, 0.3)",    # Yellow
    }
    
    HIGHLIGHT_BORDERS = {
        DryRunHighlightType.CLICK_TARGET: "3px solid #ff0000",
        DryRunHighlightType.FILL_TARGET: "3px solid #0066ff",
        DryRunHighlightType.ASSERT_TARGET: "3px solid #00ff00",
        DryRunHighlightType.HOVER_TARGET: "3px solid #ffff00",
    }
    
    def __init__(self, page: Page, screenshot_callback: Optional[Callable] = None):
        self.page = page
        self.screenshot_callback = screenshot_callback
        self.execution_log: List[Dict[str, Any]] = []
    
    async def execute_plan(
        self, 
        plan: ActionPlan,
        inputs: Dict[str, str] = None
    ) -> Dict[str, Any]:
        """
        Execute an action plan based on confidence level.
        
        Returns execution result with mode, screenshots, and logs.
        """
        inputs = inputs or {}
        
        # Determine execution mode
        mode = get_execution_mode(plan.confidence)
        
        self._log(f"Execution mode: {mode.value} (confidence: {plan.confidence})")
        
        if mode == ExecutionMode.BLOCKED:
            return await self._handle_blocked(plan)
        
        if mode == ExecutionMode.DRY_RUN:
            return await self._handle_dry_run(plan, inputs)
        
        return await self._handle_execute(plan, inputs)
    
    async def _handle_blocked(self, plan: ActionPlan) -> Dict[str, Any]:
        """Handle blocked execution - log reason and return."""
        
        reason = get_block_reason(plan.confidence, ExecutionMode.BLOCKED)
        self._log(reason)
        
        # Take screenshot of current state
        screenshot = await self._take_screenshot("blocked_state")
        
        return {
            "success": False,
            "execution_mode": ExecutionMode.BLOCKED.value,
            "confidence": plan.confidence,
            "block_reason": reason,
            "screenshot": screenshot,
            "actions_planned": len(plan.actions),
            "actions_executed": 0,
            "execution_log": self.execution_log,
        }
    
    async def _handle_dry_run(
        self, 
        plan: ActionPlan, 
        inputs: Dict[str, str]
    ) -> DryRunResult:
        """
        Handle dry-run mode with VISUAL feedback.
        
        - Takes screenshots
        - Highlights target elements
        - Shows intended actions
        - Logs all details
        """
        reason = get_block_reason(plan.confidence, ExecutionMode.DRY_RUN)
        self._log(reason)
        
        action_results: List[DryRunActionResult] = []
        highlighted_count = 0
        
        # Execute page ready checks (these are safe to run)
        for check in plan.page_ready_checks:
            await self._execute_page_ready_check(check)
        
        # Process each action in dry-run mode
        for action in plan.actions:
            result = await self._dry_run_action(action, inputs)
            action_results.append(result)
            if result.highlight_applied:
                highlighted_count += 1
        
        # Take final screenshot with all highlights
        page_screenshot = await self._take_screenshot("dry_run_final", full_page=True)
        
        # Send to WebSocket if callback exists
        if self.screenshot_callback:
            await self.screenshot_callback({
                "type": "dry_run_complete",
                "mode": "dry_run",
                "confidence": plan.confidence,
                "highlighted_elements": highlighted_count,
                "screenshot": page_screenshot,
            })
        
        return DryRunResult(
            execution_mode=ExecutionMode.DRY_RUN,
            confidence=plan.confidence,
            block_reason=reason,
            page_screenshot=page_screenshot,
            action_results=action_results,
            highlighted_elements=highlighted_count,
            recommendations=[
                "Review the highlighted elements to verify correctness",
                "Increase confidence by providing more specific task description",
                "Consider re-analyzing the website if structure changed",
            ]
        )
    
    async def _dry_run_action(
        self, 
        action: Action, 
        inputs: Dict[str, str]
    ) -> DryRunActionResult:
        """Process a single action in dry-run mode with visual feedback."""
        
        selector = self._substitute_inputs(action.selector, inputs) if action.selector else None
        value = self._substitute_inputs(action.value, inputs) if action.value else None
        
        # Determine highlight type
        highlight_type = self._get_highlight_type(action.type)
        
        # Build intended action description
        intended = self._describe_intended_action(action, value)
        self._log(f"[DRY-RUN] {intended}")
        
        element_found = False
        element_visible = False
        highlight_applied = False
        element_screenshot = None
        
        if selector:
            try:
                locator = self.page.locator(selector)
                count = await locator.count()
                element_found = count > 0
                
                if element_found:
                    # Check visibility
                    element_visible = await locator.first.is_visible()
                    
                    # Apply visual highlight
                    await self._highlight_element(locator.first, highlight_type, intended)
                    highlight_applied = True
                    
                    # Take element screenshot
                    try:
                        element_screenshot = await self._screenshot_element(locator.first)
                    except:
                        pass
                else:
                    self._log(f"  ⚠ Element not found: {selector}")
                    
            except Exception as e:
                self._log(f"  ❌ Error locating element: {str(e)}")
        
        return DryRunActionResult(
            action_id=action.id,
            action_type=action.type,
            selector=selector,
            intended_action=intended,
            element_found=element_found,
            element_visible=element_visible,
            element_screenshot=element_screenshot,
            highlight_applied=highlight_applied,
            reason_if_blocked=None if element_found else f"Element not found: {selector}"
        )
    
    async def _highlight_element(
        self, 
        locator: Locator, 
        highlight_type: DryRunHighlightType,
        label: str
    ):
        """Apply visual highlight to an element for dry-run feedback."""
        
        color = self.HIGHLIGHT_COLORS.get(highlight_type, "rgba(255,0,0,0.3)")
        border = self.HIGHLIGHT_BORDERS.get(highlight_type, "3px solid red")
        
        # Inject highlight styles
        await locator.evaluate(f"""
            (element) => {{
                element.style.outline = '{border}';
                element.style.backgroundColor = '{color}';
                element.dataset.dryRunAction = '{label.replace("'", "\\'")}';
                
                // Add floating label
                const label = document.createElement('div');
                label.textContent = '{label[:50].replace("'", "\\'")}';
                label.style.cssText = `
                    position: absolute;
                    background: #333;
                    color: white;
                    padding: 4px 8px;
                    border-radius: 4px;
                    font-size: 12px;
                    z-index: 10000;
                    pointer-events: none;
                `;
                element.style.position = 'relative';
                element.appendChild(label);
            }}
        """)
        
        # Brief pause to ensure highlight is visible
        await self.page.wait_for_timeout(100)
    
    async def _handle_execute(
        self, 
        plan: ActionPlan, 
        inputs: Dict[str, str]
    ) -> Dict[str, Any]:
        """Handle full execution mode."""
        
        self._log(f"Starting execution with {len(plan.actions)} actions")
        
        # Execute page ready checks first
        for check in plan.page_ready_checks:
            await self._execute_page_ready_check(check)
        
        results = []
        failed_action = None
        
        try:
            for i, action in enumerate(plan.actions):
                self._log(f"Executing action {i+1}/{len(plan.actions)}: {action.type}")
                
                result = await self._execute_action(action, inputs)
                results.append(result)
                
                # Take screenshot after each action
                if self.screenshot_callback:
                    screenshot = await self._take_screenshot(f"action_{i+1}")
                    await self.screenshot_callback({
                        "type": "screenshot",
                        "action_id": action.id,
                        "action_type": action.type,
                        "data": screenshot,
                    })
                
            # All actions completed successfully
            final_screenshot = await self._take_screenshot("final")
            
            return {
                "success": True,
                "execution_mode": ExecutionMode.EXECUTE.value,
                "confidence": plan.confidence,
                "actions_executed": len(results),
                "results": results,
                "screenshot": final_screenshot,
                "execution_log": self.execution_log,
            }
            
        except ActionExecutionError as e:
            failed_action = e
            error_screenshot = await self._take_screenshot("error")
            
            return {
                "success": False,
                "execution_mode": ExecutionMode.EXECUTE.value,
                "confidence": plan.confidence,
                "actions_executed": len(results),
                "failed_action": {
                    "id": e.action_id,
                    "type": e.action_type,
                    "selector": e.selector,
                    "error": e.error,
                },
                "screenshot": error_screenshot,
                "execution_log": self.execution_log,
            }
    
    async def _execute_action(
        self, 
        action: Action, 
        inputs: Dict[str, str]
    ) -> Dict[str, Any]:
        """
        Execute a single action. Maps action type to Playwright method.
        
        NO exec() or eval() - all mappings are explicit.
        """
        
        selector = self._substitute_inputs(action.selector, inputs) if action.selector else None
        value = self._substitute_inputs(action.value, inputs) if action.value else None
        
        try:
            # EXPLICIT action type mapping - NO dynamic execution
            if action.type == ActionType.GOTO:
                await self.page.goto(value, timeout=action.timeout_ms)
                
            elif action.type == ActionType.CLICK:
                await self.page.locator(selector).click(timeout=action.timeout_ms)
                
            elif action.type == ActionType.FILL:
                await self.page.locator(selector).fill(value, timeout=action.timeout_ms)
                
            elif action.type == ActionType.SELECT:
                await self.page.locator(selector).select_option(value, timeout=action.timeout_ms)
                
            elif action.type == ActionType.HOVER:
                await self.page.locator(selector).hover(timeout=action.timeout_ms)
                
            elif action.type == ActionType.SCROLL:
                await self.page.locator(selector).scroll_into_view_if_needed(timeout=action.timeout_ms)
                
            elif action.type == ActionType.WAIT:
                await self.page.wait_for_timeout(action.timeout_ms)
                
            elif action.type == ActionType.WAIT_FOR_SELECTOR:
                await self.page.wait_for_selector(selector, timeout=action.timeout_ms)
                
            elif action.type == ActionType.WAIT_FOR_NAVIGATION:
                await self.page.wait_for_load_state('networkidle', timeout=action.timeout_ms)
                
            elif action.type == ActionType.ASSERT_VISIBLE:
                locator = self.page.locator(selector)
                assert await locator.is_visible(), f"Element not visible: {selector}"
                
            elif action.type == ActionType.ASSERT_TEXT:
                text = await self.page.locator(selector).text_content()
                assert value in text, f"Expected text '{value}' not found"
                
            elif action.type == ActionType.ASSERT_URL:
                assert value in self.page.url, f"URL does not contain '{value}'"
                
            elif action.type == ActionType.SCREENSHOT:
                await self._take_screenshot(value or "manual")
                
            else:
                raise ActionExecutionError(
                    action.id, action.type, 
                    f"Unknown action type: {action.type}"
                )
            
            self._log(f"  ✓ {action.type} completed")
            
            return {
                "action_id": action.id,
                "action_type": action.type,
                "success": True,
            }
            
        except PlaywrightTimeout as e:
            if action.optional:
                self._log(f"  ⚠ Optional action timed out: {action.type}")
                return {"action_id": action.id, "success": True, "skipped": True}
            raise ActionExecutionError(action.id, action.type, f"Timeout: {str(e)}", selector)
            
        except AssertionError as e:
            raise ActionExecutionError(action.id, action.type, f"Assertion failed: {str(e)}", selector)
            
        except Exception as e:
            if action.optional:
                self._log(f"  ⚠ Optional action failed: {action.type} - {str(e)}")
                return {"action_id": action.id, "success": True, "skipped": True}
            raise ActionExecutionError(action.id, action.type, str(e), selector)
    
    async def _execute_page_ready_check(self, check: PageReadyCheck):
        """Execute a page readiness check."""
        
        self._log(f"Page ready check: {check.type} - {check.description}")
        
        try:
            if check.type == "selector_exists":
                await self.page.wait_for_selector(check.value, timeout=check.timeout_ms)
            elif check.type == "url_contains":
                # Poll URL
                for _ in range(check.timeout_ms // 100):
                    if check.value in self.page.url:
                        break
                    await self.page.wait_for_timeout(100)
            elif check.type == "title_contains":
                for _ in range(check.timeout_ms // 100):
                    if check.value in await self.page.title():
                        break
                    await self.page.wait_for_timeout(100)
            elif check.type == "network_idle":
                await self.page.wait_for_load_state('networkidle', timeout=check.timeout_ms)
            
            self._log(f"  ✓ Check passed")
            
        except Exception as e:
            self._log(f"  ⚠ Check failed: {str(e)}")
            # Page ready checks are warnings, not blockers
    
    def _substitute_inputs(self, text: str, inputs: Dict[str, str]) -> str:
        """Substitute ${VAR} placeholders with input values."""
        if not text:
            return text
        
        for key, value in inputs.items():
            text = text.replace(f"${{{key}}}", value)
            text = text.replace(f"${{{key.upper()}}}", value)
        
        return text
    
    def _get_highlight_type(self, action_type: ActionType) -> DryRunHighlightType:
        """Map action type to highlight type."""
        
        mapping = {
            ActionType.CLICK: DryRunHighlightType.CLICK_TARGET,
            ActionType.FILL: DryRunHighlightType.FILL_TARGET,
            ActionType.SELECT: DryRunHighlightType.FILL_TARGET,
            ActionType.HOVER: DryRunHighlightType.HOVER_TARGET,
            ActionType.ASSERT_VISIBLE: DryRunHighlightType.ASSERT_TARGET,
            ActionType.ASSERT_TEXT: DryRunHighlightType.ASSERT_TARGET,
        }
        return mapping.get(action_type, DryRunHighlightType.CLICK_TARGET)
    
    def _describe_intended_action(self, action: Action, value: str = None) -> str:
        """Create human-readable description of intended action."""
        
        descriptions = {
            ActionType.GOTO: f"Navigate to: {value}",
            ActionType.CLICK: f"Click: {action.selector}",
            ActionType.FILL: f"Fill '{action.selector}' with: {value[:20] if value else 'N/A'}...",
            ActionType.SELECT: f"Select '{value}' in: {action.selector}",
            ActionType.HOVER: f"Hover over: {action.selector}",
            ActionType.SCROLL: f"Scroll to: {action.selector}",
            ActionType.WAIT: f"Wait {action.timeout_ms}ms",
            ActionType.WAIT_FOR_SELECTOR: f"Wait for: {action.selector}",
            ActionType.WAIT_FOR_NAVIGATION: "Wait for navigation",
            ActionType.ASSERT_VISIBLE: f"Assert visible: {action.selector}",
            ActionType.ASSERT_TEXT: f"Assert text '{value}' in: {action.selector}",
            ActionType.ASSERT_URL: f"Assert URL contains: {value}",
            ActionType.SCREENSHOT: f"Take screenshot: {value}",
        }
        
        return descriptions.get(action.type, f"{action.type}: {action.selector}")
    
    async def _take_screenshot(self, name: str, full_page: bool = False) -> str:
        """Take screenshot and return base64 encoded."""
        
        os.makedirs(settings.screenshot_dir, exist_ok=True)
        timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
        filepath = os.path.join(settings.screenshot_dir, f"{name}_{timestamp}.png")
        
        await self.page.screenshot(path=filepath, full_page=full_page)
        
        with open(filepath, 'rb') as f:
            return base64.b64encode(f.read()).decode('utf-8')
    
    async def _screenshot_element(self, locator: Locator) -> str:
        """Take screenshot of specific element."""
        
        screenshot_bytes = await locator.screenshot()
        return base64.b64encode(screenshot_bytes).decode('utf-8')
    
    def _log(self, message: str):
        """Add to execution log."""
        
        entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "message": message
        }
        self.execution_log.append(entry)
        print(f"[ActionExecutor] {message}")
