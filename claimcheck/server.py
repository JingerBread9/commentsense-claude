"""Local API for the Chrome extension.

Run:  python -m claimcheck.server
The API key stays here (read from .env). The extension only talks to
http://127.0.0.1:8765 and never sees the key.
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

import os

from . import config, pipeline

DEADLINE_S = float(os.getenv("CLAIMCHECK_DEADLINE", "30"))

app = FastAPI(title="claimcheck")


class CheckRequest(BaseModel):
    comment: str = Field(min_length=1, max_length=5000)
    use_citations: bool = True


@app.get("/")
def root():
    return {"ok": True, "message": "claimcheck server is running. The Chrome extension calls POST /check."}


@app.get("/health")
def health():
    return {"ok": True, "model": config.MODEL}


@app.post("/check")
def check(req: CheckRequest):  # sync def: FastAPI runs it in a worker thread
    try:
        output = pipeline.run(req.comment, use_citations=req.use_citations, deadline_s=DEADLINE_S)
    except Exception as e:  # surface API errors (bad key, rate limit) to the UI
        raise HTTPException(status_code=502, detail=f"{type(e).__name__}: {e}")
    output["saved_to"] = str(pipeline.save(output))
    # The extension doesn't need full page text; keep the response small.
    for c in output["claims"]:
        c.pop("documents", None)
    return output


def main():
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765)


if __name__ == "__main__":
    main()
