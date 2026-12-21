from fastapi import FastAPI

app = FastAPI(title="Unshwn")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
