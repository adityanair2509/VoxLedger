from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from typing import Literal
from app.ai.extraction import extract
from app.ai.intent import Message, classify, route
from app.ai.provider import provider_for

from app.core.config import Settings
from app.repositories.mock import InMemoryDraftRepository, JsonCatalogueRepository
from app.schemas.models import HealthResponse


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings if settings is not None else Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.catalogue = JsonCatalogueRepository(config.catalogue_path)
        application.state.drafts = InMemoryDraftRepository()
        yield

    application = FastAPI(title=config.app_name, version="0.1.0", lifespan=lifespan)

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    def health() -> HealthResponse:
        return HealthResponse(service=config.app_name)

    provider = provider_for(config, config.llm_provider or "local")

    @application.post("/api/v1/ai/extract", tags=["AI"])
    def extract_text(message: Message, request: Request, selected_intent: Literal["CREATE_INVOICE"] | None = None):
        try:
            return extract(message, provider, request.app.state.catalogue, selected_intent=selected_intent)
        except RuntimeError:
            raise HTTPException(502, "Extraction unavailable or invalid. Please clarify and retry.") from None

    @application.post("/api/v1/ai/classify", tags=["AI"])
    def classify_text(message: Message):
        return route(classify(message, provider))

    return application


app = create_app()
