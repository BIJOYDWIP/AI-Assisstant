from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import os
import sys
import asyncio

# Windows requires this for Playwright subprocess handling
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from app.core.database import db
from app.core.config import get_settings
from app.api import websites_router, scripts_router, execution_router, control_panel_router

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events."""
    # Startup
    print("Starting AI Web Automation Platform...")
    await db.connect()
    
    # Note: Playwright is initialized lazily on first use
    # to avoid Windows asyncio subprocess issues at startup
    
    # Create directories
    os.makedirs(settings.screenshot_dir, exist_ok=True)
    os.makedirs(settings.video_dir, exist_ok=True)
    
    print("Application started successfully!")
    print("Playwright will initialize on first execution request.")
    
    yield
    
    # Shutdown
    print("Shutting down...")
    # Import here to avoid circular imports and lazy init issues
    from app.services import playwright_executor
    if playwright_executor.browser:
        await playwright_executor.stop()
    await db.disconnect()
    print("Shutdown complete.")


# Create FastAPI app
app = FastAPI(
    title="AI Web Automation Platform",
    description="AI-powered web automation using Gemini and Playwright",
    version="1.0.0",
    lifespan=lifespan,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files for screenshots
app.mount("/screenshots", StaticFiles(directory=settings.screenshot_dir), name="screenshots")

# Include routers
app.include_router(websites_router)
app.include_router(scripts_router)
app.include_router(execution_router)
app.include_router(control_panel_router)


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "AI Web Automation Platform",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "database": "connected" if db.client else "disconnected",
        "playwright": "ready",
    }


@app.get("/api/config")
async def get_config():
    """Get public configuration."""
    return {
        "max_retries": 3,
        "screenshot_dir": settings.screenshot_dir,
        "headless_mode": settings.headless,
    }
