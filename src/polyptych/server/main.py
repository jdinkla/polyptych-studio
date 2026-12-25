"""FastAPI application factory and the ``polyptych serve`` entry point."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import FileResponse

from .options import REPO_ROOT
from .routes import router

# Vite builds the SPA here (see web/vite.config.ts: outDir "../build/web").
BUILD_DIR = REPO_ROOT / "build" / "web"


def create_app() -> FastAPI:
    app = FastAPI(title="Polyptych", version="0.1.0")

    app.include_router(router)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True, "spa_built": BUILD_DIR.exists()}

    # Serve the built SPA (production / `just web build`). In dev the frontend
    # is served by Vite and this catch-all is simply unused.
    if BUILD_DIR.exists():

        @app.get("/{full_path:path}")
        def spa(full_path: str) -> FileResponse:
            candidate = (BUILD_DIR / full_path).resolve()
            if (
                full_path
                and candidate.is_relative_to(BUILD_DIR.resolve())
                and candidate.is_file()
            ):
                return FileResponse(candidate)
            return FileResponse(BUILD_DIR / "index.html")

    return app


app = create_app()


def serve(port: int = 4500, host: str = "127.0.0.1", reload: bool = False) -> None:
    """Run the backend with uvicorn (called by ``polyptych serve``)."""
    import uvicorn

    if reload:
        uvicorn.run(
            "polyptych.server.main:app",
            host=host,
            port=port,
            reload=True,
            reload_dirs=[str(REPO_ROOT / "src" / "polyptych" / "server")],
        )
    else:
        uvicorn.run(app, host=host, port=port)
