from motor.motor_asyncio import AsyncIOMotorClient
from app.core.config import get_settings

settings = get_settings()


class Database:
    """MongoDB database connection manager."""
    
    client: AsyncIOMotorClient = None
    
    async def connect(self):
        """Connect to MongoDB."""
        self.client = AsyncIOMotorClient(settings.mongodb_url)
        print(f"Connected to MongoDB at {settings.mongodb_url}")
    
    async def disconnect(self):
        """Disconnect from MongoDB."""
        if self.client:
            self.client.close()
            print("Disconnected from MongoDB")
    
    def get_database(self):
        """Get database instance."""
        return self.client[settings.database_name]
    
    def get_collection(self, name: str):
        """Get collection by name."""
        return self.get_database()[name]


# Global database instance
db = Database()


# Dependency for FastAPI
async def get_db():
    """Dependency to get database instance."""
    return db
