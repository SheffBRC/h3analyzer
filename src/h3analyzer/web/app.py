"""FastAPI backend. Stateless: uploads are analyzed in memory and never stored."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import service, sessions

STATIC = Path(__file__).parent / "static"


class PathRequest(BaseModel):
    path: str


def create_app(allow_local_path: bool | None = None) -> FastAPI:
    """``allow_local_path``: let the client name a folder on the server's disk.

    Only safe when the server runs on the user's own machine (loopback), so it is
    off unless enabled explicitly or via H3_ALLOW_LOCAL_PATH=1 (set by ``serve`` on 127.0.0.1).
    """
    if allow_local_path is None:
        allow_local_path = os.environ.get("H3_ALLOW_LOCAL_PATH") == "1"
    app = FastAPI(title="h3analyzer", version="0.1.0")
    app.add_middleware(GZipMiddleware, minimum_size=1000)  # day snapshots are verbose JSON

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/config")
    def config() -> dict:
        return {
            "allow_local_path": allow_local_path,
            "max_files": service.MAX_FILES,
            "max_file_mb": service.MAX_FILE_BYTES // (1024 * 1024),
        }

    @app.post("/api/analyze")
    async def analyze_uploads(files: list[UploadFile] = File(...)) -> dict:
        uploads: list[tuple[str, bytes]] = []
        total = 0
        for f in files:
            data = await f.read(service.MAX_FILE_BYTES + 1)
            if len(data) > service.MAX_FILE_BYTES:
                raise HTTPException(413, f"{f.filename}: файл больше {service.MAX_FILE_BYTES // 2**20} МБ")
            total += len(data)
            if total > service.MAX_TOTAL_BYTES or len(uploads) >= service.MAX_FILES * 2:
                raise HTTPException(413, "Слишком много данных за один запрос")
            uploads.append((f.filename or "unnamed", data))
        return _run(service.analyze, uploads)

    @app.post("/api/watch/sync")
    async def watch_sync(
        manifest: str = Form(...), session: str = Form(""), files: list[UploadFile] = File(default=[])
    ) -> dict:
        """Browser-side folder watching: upload only new/changed saves, get the analysis back."""
        try:
            parsed = json.loads(manifest)
        except ValueError:
            raise HTTPException(400, "Некорректный список файлов") from None
        uploads: list[tuple[str, bytes]] = []
        total = 0
        for f in files:
            data = await f.read(service.MAX_FILE_BYTES + 1)
            if len(data) > service.MAX_FILE_BYTES:
                raise HTTPException(413, f"{f.filename}: файл больше {service.MAX_FILE_BYTES // 2**20} МБ")
            total += len(data)
            if total > service.MAX_TOTAL_BYTES:
                raise HTTPException(413, "Слишком много данных за один запрос")
            uploads.append((f.filename or "unnamed", data))
        return await run_in_threadpool(_run, sessions.sync, session or None, parsed, uploads)

    @app.post("/api/analyze-path")
    def analyze_path(req: PathRequest) -> dict:
        if not allow_local_path:
            raise HTTPException(403, "Чтение локальных путей отключено на этом сервере")
        return _run(service.analyze_folder, req.path)

    @app.post("/api/folder-state")
    def folder_state(req: PathRequest) -> dict:
        if not allow_local_path:
            raise HTTPException(403, "Чтение локальных путей отключено на этом сервере")
        return _run(service.folder_state, req.path)

    app.mount("/assets", StaticFiles(directory=STATIC), name="assets")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    return app


def _run(fn, *args) -> dict:
    try:
        return fn(*args)
    except service.InputError as e:
        raise HTTPException(400, str(e)) from e


app = create_app()
