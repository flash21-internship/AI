import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app import extract

app = FastAPI(title="AI")


class Question(BaseModel):
    content: str = Field(min_length=1, max_length=16000)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/extract")
def extract_criteria(question: Question) -> extract.Extracted:
    try:
        return extract.run(question.content)
    except httpx.TimeoutException:
        raise HTTPException(504, "모델 응답 시간이 초과되었습니다.") from None
    except httpx.HTTPError:
        raise HTTPException(503, "모델 서버를 사용할 수 없습니다.") from None
    except (KeyError, TypeError, ValueError):
        raise HTTPException(502, "모델 응답을 해석할 수 없습니다.") from None
