from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class CrawlStatus(str, Enum):
    PENDING = "pending"
    CRAWLING = "crawling"
    COMPLETE = "complete"
    FAILED = "failed"


class ScriptStatus(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    DEPRECATED = "deprecated"


class ExecutionStatus(str, Enum):
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"


class WebsiteProfile(BaseModel):
    """Website profile model for storing website metadata."""
    
    id: Optional[str] = Field(None, alias="_id")
    url: str
    domain: str
    crawl_status: CrawlStatus = CrawlStatus.PENDING
    dom_structure: Optional[Dict[str, Any]] = None
    page_analysis: Optional[Dict[str, Any]] = None
    auth_required: bool = False
    auth_type: Optional[str] = None
    confidence_score: float = 0.0
    last_crawled_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    
    class Config:
        populate_by_name = True
        json_encoders = {datetime: lambda v: v.isoformat()}


class PlaywrightScript(BaseModel):
    """Playwright script model for storing automation scripts."""
    
    id: Optional[str] = Field(None, alias="_id")
    website_id: str
    version: int = 1
    task_description: str
    script_code: str
    selectors: Dict[str, Any] = Field(default_factory=dict)
    status: ScriptStatus = ScriptStatus.DRAFT
    success_rate: float = 0.0
    execution_count: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    
    class Config:
        populate_by_name = True
        json_encoders = {datetime: lambda v: v.isoformat()}


class SelectorMapping(BaseModel):
    """Selector mapping for resilient element targeting."""
    
    id: Optional[str] = Field(None, alias="_id")
    website_id: str
    element_purpose: str
    primary_selector: str
    fallback_selectors: List[str] = Field(default_factory=list)
    last_validated_at: Optional[datetime] = None
    failure_count: int = 0
    
    class Config:
        populate_by_name = True


class ExecutionHistory(BaseModel):
    """Execution history for tracking script runs."""
    
    id: Optional[str] = Field(None, alias="_id")
    script_id: str
    website_id: str
    task_description: str
    status: ExecutionStatus = ExecutionStatus.RUNNING
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    screenshots: List[str] = Field(default_factory=list)
    video_path: Optional[str] = None
    retry_count: int = 0
    execution_log: List[Dict[str, Any]] = Field(default_factory=list)
    
    class Config:
        populate_by_name = True
        json_encoders = {datetime: lambda v: v.isoformat()}


class ErrorLog(BaseModel):
    """Error log for tracking failures."""
    
    id: Optional[str] = Field(None, alias="_id")
    execution_id: str
    script_id: str
    error_type: str
    error_message: str
    stack_trace: Optional[str] = None
    dom_snapshot: Optional[str] = None
    selector_tried: Optional[str] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    resolved: bool = False
    resolution: Optional[str] = None
    
    class Config:
        populate_by_name = True
