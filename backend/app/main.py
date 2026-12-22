
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.app.database import Base, engine
from backend.app.models import commerce

from backend.app.routers.auth import (
    router as auth_router,
    auth_router as signup_login_router
)
from backend.app.routers.restaurants import router as restaurants_router
from backend.app.routers.cart import router as cart_router
from backend.app.routers.orders import router as orders_router

from backend.app.mcp_server import mcp


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)

    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie Commerce API",
    description="Food ordering backend powered by MCP",
    version="1.0.0",
    lifespan=lifespan
)


# Authentication routes
app.include_router(auth_router)
app.include_router(signup_login_router)

# Commerce routes
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)


# MCP Streamable HTTP endpoint
app.mount(
    "/mcp",
    mcp.streamable_http_app(streamable_http_path="/")
)


@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie",
        "status": "running"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}
