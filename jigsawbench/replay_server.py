"""Local static serving with byte ranges for video playback and seeking."""
from pathlib import Path

from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles


def create_app(directory):
    return Starlette(routes=[Mount('/', app=StaticFiles(directory=Path(directory), html=True))])


def serve(directory, port):
    import uvicorn
    uvicorn.run(create_app(directory), host='127.0.0.1', port=port, log_level='warning')
