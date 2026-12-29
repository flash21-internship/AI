from fastapi import FastAPI

app = FastAPI(title="AI")


@app.get("/health")
def health():
    return {"status": "ok"}
