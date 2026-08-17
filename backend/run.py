#!/usr/bin/env python
"""Local dev entry point: `python run.py` (B-40)."""
import uvicorn

from app.config import API_SETTINGS

if __name__ == "__main__":
    uvicorn.run("app.main:app", host=API_SETTINGS.host, port=API_SETTINGS.port, reload=False)
