from fastapi import FastAPI

from cookcircle_api.health import routes as health_routes


def create_app() -> FastAPI:
    app = FastAPI(title="CookCircle API", version="0.1.0")
    app.include_router(health_routes.router)
    return app


app = create_app()
