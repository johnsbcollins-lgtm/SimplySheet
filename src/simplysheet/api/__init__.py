"""HTTP API for the React frontend. Start it with:

    uvicorn simplysheet.api.main:app --reload --reload-dir src --port 8000

`--reload-dir src` matters: plain `--reload` watches the whole repo, and
uploads plus Audiveris output are written under `data/`, so every upload
would restart the server and wipe the in-memory job list.
"""
