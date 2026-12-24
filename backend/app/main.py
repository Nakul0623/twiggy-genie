
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from backend.app.database import Base, engine
from backend.app.models import commerce
from mcp.server.transport_security import TransportSecuritySettings

from backend.app.routers.auth import (
    router as auth_router,
    auth_router as signup_login_router,
)
from backend.app.routers.restaurants import router as restaurants_router
from backend.app.routers.cart import router as cart_router
from backend.app.routers.orders import router as orders_router
from backend.app.routers.chat import router as chat_router

from backend.app.mcp_server import mcp


PROJECT_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_FILE = PROJECT_ROOT / "web" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)

    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie Commerce API",
    description="AI-powered food ordering platform using MCP",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(signup_login_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(chat_router)

app.mount(
    "/mcp",
    mcp.streamable_http_app(
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "twiggy-genie-obz2.onrender.com",
                "localhost:*",
                "127.0.0.1:*",
            ],
            allowed_origins=[
                "https://twiggy-genie-obz2.onrender.com",
            ],
        ),
    ),
)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND_FILE)


@app.get("/health")
def health():
    return {"status": "healthy"}
