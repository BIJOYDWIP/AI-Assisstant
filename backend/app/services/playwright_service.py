import sys
import asyncio

# Windows requires this for Playwright subprocess handling
# Must be set BEFORE importing playwright
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from playwright.async_api import async_playwright, Browser, Page, BrowserContext
from typing import Dict, Any, Optional, List, Callable
import base64
import os
import json
from datetime import datetime
from app.core.config import get_settings

settings = get_settings()


class PlaywrightExecutor:
    """Service for executing Playwright automation scripts."""
    
    def __init__(self):
        self.browser: Optional[Browser] = None
        self.playwright = None
        self.screenshot_callbacks: List[Callable] = []
    
    async def start(self):
        """Start the Playwright browser."""
        if not self.playwright:
            self.playwright = await async_playwright().start()
            self.browser = await self.playwright.chromium.launch(
                headless=settings.headless,
                args=['--disable-blink-features=AutomationControlled']
            )
            print("Playwright browser started")
    
    async def stop(self):
        """Stop the Playwright browser."""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        print("Playwright browser stopped")
    
    async def create_context(self) -> BrowserContext:
        """Create a new browser context with default settings."""
        if not self.browser:
            await self.start()
        
        context = await self.browser.new_context(
            viewport={'width': 1280, 'height': 720},
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            locale='en-US',
        )
        return context
    
    async def execute_script(
        self,
        script_code: str,
        url: str,
        screenshot_callback: Optional[Callable] = None,
        timeout: int = 60000
    ) -> Dict[str, Any]:
        """Execute a Playwright script and return results."""
        
        context = await self.create_context()
        page = await context.new_page()
        
        screenshots = []
        execution_log = []
        
        def log_step(step: str, status: str = "info"):
            entry = {
                "timestamp": datetime.utcnow().isoformat(),
                "step": step,
                "status": status
            }
            execution_log.append(entry)
        
        async def take_screenshot(name: str = None) -> str:
            """Take a screenshot and optionally send to callback."""
            timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
            filename = f"{name or 'step'}_{timestamp}.png"
            
            # Ensure screenshot directory exists
            os.makedirs(settings.screenshot_dir, exist_ok=True)
            filepath = os.path.join(settings.screenshot_dir, filename)
            
            await page.screenshot(path=filepath)
            screenshots.append(filepath)
            
            # Send to callback for live streaming
            if screenshot_callback:
                with open(filepath, 'rb') as f:
                    img_data = base64.b64encode(f.read()).decode('utf-8')
                    await screenshot_callback({
                        "type": "screenshot",
                        "data": img_data,
                        "name": name,
                        "timestamp": timestamp
                    })
            
            return filepath
        
        try:
            log_step(f"Navigating to {url}")
            await page.goto(url, timeout=timeout, wait_until='networkidle')
            await take_screenshot("initial")
            log_step("Page loaded successfully", "success")
            
            # Create execution context with helper functions
            exec_globals = {
                "page": page,
                "take_screenshot": take_screenshot,
                "log_step": log_step,
                "asyncio": asyncio,
                "os": os,
            }
            
            # Wrap script in async function if not already
            if "async def execute_task" not in script_code:
                script_code = f"""
async def execute_task(page):
    {script_code}
"""
            
            # Execute the script
            log_step("Executing automation script")
            exec(script_code, exec_globals)
            
            if "execute_task" in exec_globals:
                result = await exec_globals["execute_task"](page)
            else:
                result = {"success": True, "message": "Script executed"}
            
            await take_screenshot("final")
            log_step("Script execution completed", "success")
            
            return {
                "success": True,
                "result": result,
                "screenshots": screenshots,
                "execution_log": execution_log,
                "final_url": page.url,
            }
            
        except Exception as e:
            log_step(f"Error: {str(e)}", "error")
            
            try:
                await take_screenshot("error")
            except:
                pass
            
            return {
                "success": False,
                "error": str(e),
                "error_type": type(e).__name__,
                "screenshots": screenshots,
                "execution_log": execution_log,
                "final_url": page.url if page else url,
            }
        
        finally:
            await context.close()
    
    async def get_page_content(self, url: str) -> Dict[str, Any]:
        """Navigate to a page and get its content for analysis."""
        
        context = await self.create_context()
        page = await context.new_page()
        
        try:
            await page.goto(url, timeout=30000, wait_until='networkidle')
            
            # Get page content
            html = await page.content()
            title = await page.title()
            current_url = page.url
            
            # Take screenshot
            os.makedirs(settings.screenshot_dir, exist_ok=True)
            screenshot_path = os.path.join(
                settings.screenshot_dir, 
                f"crawl_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.png"
            )
            await page.screenshot(path=screenshot_path, full_page=True)
            
            return {
                "success": True,
                "html": html,
                "title": title,
                "url": current_url,
                "screenshot": screenshot_path,
            }
            
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "url": url,
            }
        
        finally:
            await context.close()
    
    async def validate_selector(self, url: str, selector: str) -> Dict[str, Any]:
        """Validate if a selector works on a page."""
        
        context = await self.create_context()
        page = await context.new_page()
        
        try:
            await page.goto(url, timeout=30000, wait_until='networkidle')
            
            # Try to find element
            locator = page.locator(selector)
            count = await locator.count()
            
            if count > 0:
                # Get element info
                element = locator.first
                tag = await element.evaluate("el => el.tagName.toLowerCase()")
                text = await element.text_content()
                is_visible = await element.is_visible()
                
                return {
                    "valid": True,
                    "count": count,
                    "tag": tag,
                    "text": text[:100] if text else None,
                    "visible": is_visible,
                }
            else:
                return {
                    "valid": False,
                    "count": 0,
                    "error": "No elements found",
                }
            
        except Exception as e:
            return {
                "valid": False,
                "error": str(e),
            }
        
        finally:
            await context.close()


# Singleton instance
playwright_executor = PlaywrightExecutor()
