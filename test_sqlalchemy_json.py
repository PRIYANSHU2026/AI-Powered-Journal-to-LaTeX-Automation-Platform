import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import JSON, Column, Integer
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class TestModel(Base):
    __tablename__ = 'test_json'
    id = Column(Integer, primary_key=True)
    metadata_json = Column(JSON, nullable=True)

async def test():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        
    SessionLocal = async_sessionmaker(engine)
    
    # Step 1: Create
    async with SessionLocal() as session:
        obj = TestModel()
        session.add(obj)
        await session.commit()
        
    # Step 2: Mutate with None logic
    async with SessionLocal() as session:
        obj = await session.get(TestModel, 1)
        current = obj.metadata_json or {}
        current["figures"] = [{"id": "fig_001"}]
        obj.metadata_json = current
        await session.commit()
        
    # Step 3: Check
    async with SessionLocal() as session:
        obj = await session.get(TestModel, 1)
        print("Final metadata:", obj.metadata_json)

asyncio.run(test())
