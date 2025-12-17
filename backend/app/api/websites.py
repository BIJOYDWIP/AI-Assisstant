from fastapi import APIRouter, HTTPException, BackgroundTasks
from pydantic import BaseModel, HttpUrl
from typing import Optional, Dict, Any
from datetime import datetime
from bson import ObjectId

from app.core.database import db
from app.services import gemini_service, crawler_service, playwright_executor
from app.models import WebsiteProfile, CrawlStatus

router = APIRouter(prefix="/websites", tags=["websites"])


class AnalyzeRequest(BaseModel):
    url: HttpUrl
    force_recrawl: bool = False


class AnalyzeResponse(BaseModel):
    website_id: str
    url: str
    status: str
    message: str
    analysis: Optional[Dict[str, Any]] = None


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_website(request: AnalyzeRequest, background_tasks: BackgroundTasks):
    """
    Analyze a website URL. 
    - Checks if website data already exists
    - If not, crawls and analyzes the website
    - Returns website profile with analysis
    """
    url = str(request.url)
    
    # Check if website already exists
    websites_collection = db.get_collection("websites")
    existing = await websites_collection.find_one({"url": url})
    
    if existing and not request.force_recrawl:
        # Return existing data
        if existing.get("crawl_status") == CrawlStatus.COMPLETE.value:
            return AnalyzeResponse(
                website_id=str(existing["_id"]),
                url=url,
                status="exists",
                message="Website already analyzed. Use force_recrawl=true to re-analyze.",
                analysis=existing.get("page_analysis")
            )
        elif existing.get("crawl_status") == CrawlStatus.CRAWLING.value:
            return AnalyzeResponse(
                website_id=str(existing["_id"]),
                url=url,
                status="crawling",
                message="Website is currently being analyzed. Please wait.",
            )
    
    # Create or update website profile
    website_data = {
        "url": url,
        "domain": request.url.host,
        "crawl_status": CrawlStatus.CRAWLING.value,
        "created_at": datetime.utcnow(),
    }
    
    if existing:
        website_id = existing["_id"]
        await websites_collection.update_one(
            {"_id": website_id},
            {"$set": {"crawl_status": CrawlStatus.CRAWLING.value}}
        )
    else:
        result = await websites_collection.insert_one(website_data)
        website_id = result.inserted_id
    
    # Start crawling in background
    background_tasks.add_task(crawl_and_analyze, str(website_id), url)
    
    return AnalyzeResponse(
        website_id=str(website_id),
        url=url,
        status="started",
        message="Website analysis started. Poll /websites/{id}/status for results.",
    )


async def crawl_and_analyze(website_id: str, url: str):
    """Background task to crawl and analyze website."""
    
    websites_collection = db.get_collection("websites")
    
    try:
        # Use HTTP crawler for initial analysis (more reliable on Windows)
        # Playwright will be used for execution phase
        page_result = await crawler_service.fetch_page(url)
        
        if not page_result["success"]:
            raise Exception(page_result.get("error", "Failed to fetch page"))
        
        html = page_result["content"]
        
        # Extract DOM structure
        dom_structure = await crawler_service.extract_dom_structure(html, url)
        
        # Get clean HTML for AI analysis
        clean_html = crawler_service.get_clean_html(html)
        
        # Analyze with Gemini AI
        ai_analysis = await gemini_service.analyze_website(clean_html, url)
        
        # Calculate confidence score
        confidence = 0.8
        if "error" in ai_analysis:
            confidence = 0.3
        elif ai_analysis.get("forms") and ai_analysis.get("interactive_elements"):
            confidence = 0.9
        
        # Update database
        await websites_collection.update_one(
            {"_id": ObjectId(website_id)},
            {"$set": {
                "crawl_status": CrawlStatus.COMPLETE.value,
                "dom_structure": dom_structure,
                "page_analysis": ai_analysis,
                "confidence_score": confidence,
                "last_crawled_at": datetime.utcnow(),
                "screenshot": page_result.get("screenshot"),
            }}
        )
        
        print(f"Website {url} analyzed successfully")
        
    except Exception as e:
        print(f"Error analyzing website {url}: {str(e)}")
        await websites_collection.update_one(
            {"_id": ObjectId(website_id)},
            {"$set": {
                "crawl_status": CrawlStatus.FAILED.value,
                "error": str(e),
            }}
        )


@router.get("/{website_id}")
async def get_website(website_id: str):
    """Get website profile by ID."""
    
    websites_collection = db.get_collection("websites")
    
    try:
        website = await websites_collection.find_one({"_id": ObjectId(website_id)})
    except:
        raise HTTPException(status_code=400, detail="Invalid website ID")
    
    if not website:
        raise HTTPException(status_code=404, detail="Website not found")
    
    website["_id"] = str(website["_id"])
    return website


@router.get("/{website_id}/status")
async def get_website_status(website_id: str):
    """Get website crawl status."""
    
    websites_collection = db.get_collection("websites")
    
    try:
        website = await websites_collection.find_one(
            {"_id": ObjectId(website_id)},
            {"crawl_status": 1, "error": 1, "confidence_score": 1}
        )
    except:
        raise HTTPException(status_code=400, detail="Invalid website ID")
    
    if not website:
        raise HTTPException(status_code=404, detail="Website not found")
    
    return {
        "website_id": website_id,
        "status": website.get("crawl_status"),
        "error": website.get("error"),
        "confidence_score": website.get("confidence_score"),
    }


@router.get("/")
async def list_websites(limit: int = 20, skip: int = 0):
    """List all analyzed websites."""
    
    websites_collection = db.get_collection("websites")
    
    cursor = websites_collection.find().sort("created_at", -1).skip(skip).limit(limit)
    websites = await cursor.to_list(length=limit)
    
    for website in websites:
        website["_id"] = str(website["_id"])
    
    return {"websites": websites, "count": len(websites)}


@router.delete("/{website_id}")
async def delete_website(website_id: str):
    """Delete a website and its associated data."""
    
    websites_collection = db.get_collection("websites")
    scripts_collection = db.get_collection("scripts")
    
    try:
        # Delete associated scripts
        await scripts_collection.delete_many({"website_id": website_id})
        
        # Delete website
        result = await websites_collection.delete_one({"_id": ObjectId(website_id)})
        
        if result.deleted_count == 0:
            raise HTTPException(status_code=404, detail="Website not found")
        
        return {"message": "Website deleted successfully"}
    except Exception as e:
        if "not found" in str(e):
            raise
        raise HTTPException(status_code=400, detail=str(e))
