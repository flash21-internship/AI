import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import extract
from app.main import app


def c(kind, quote, preferred=False, **values):
    return {"type": kind, "quote": quote, "preferred": preferred, **values}


def paper(quote, count=None, years=None, authors=(), indexes=(), op="이상", preferred=False):
    return c("paper", quote, preferred, count=count, op=op, years=years, authors=list(authors), indexes=list(indexes))


def convert(content, *conditions, op="and", intent="search"):
    return extract.convert({"intent": intent, "op": op, "conditions": list(conditions)}, content)


def only(result):
    assert result.required["op"] == "and" and len(result.required["items"]) == 1
    return {k: v for k, v in result.required["items"][0].items() if k not in ("id", "operator")}


def test_papers_follow_backend_contract():
    text = "최근 2년 SCIE 1저자 논문 2편 초과"
    assert only(convert(text, paper(text, 2, 2, ["1저자"], ["SCIE"], "초과"))) == {
        "field": "scie_first_author_count", "value": 3, "years": 2,
    }
    text = "최근 4년 주저자 KCI 논문 3편 이상"
    assert only(convert(text, paper(text, 3, 4, ["주저자"], ["KCI"]))) == {
        "field": "paper_count", "years": 4,
        "value": {"min_count": 3, "authors": ["1저자", "교신저자"], "indexes": ["KCI"]},
    }
    # SCI를 SCIE로 바꾸지 않는다.
    assert only(convert("SCI 논문", paper("SCI 논문", indexes=["SCI"])))["field"] == "sci_paper_count"
    assert convert("SCI 논문", paper("SCI 논문", indexes=["SCIE"])).required is None


@pytest.mark.parametrize(
    "text,condition",
    [
        ("KCI 논문 3편 이상", paper("KCI 논문 3편 이상", 5, None, [], ["KCI"])),  # 지어낸 숫자
        ("KCI 논문 3편 이하", paper("KCI 논문 3편 이하", 3, None, [], ["KCI"], "이하")),
        ("2023년 이후 KCI 논문", paper("2023년 이후 KCI 논문", None, None, [], ["KCI"])),
        ("대학 경력 없는 사람", c("career", "대학 경력 없는", workplace="대학", years=None, op="이상")),
        ("박사인 지원자", c("degree", "박사인", level="박사", major=None)),
        ("친절한 사람", c("other", "친절한")),
        ("친절한 사람", c("field", "로봇 분야", value="로봇")),  # 말하지 않은 조건
    ],
)
def test_untranslatable_conditions_are_reported_not_dropped(text, condition):
    result = convert(text, condition)
    assert result.required is None
    assert condition["quote"] in result.notice


def test_supported_part_is_kept_with_a_notice():
    result = convert(
        "의사면허 있는 로봇 분야", c("other", "의사면허 있는"), c("field", "로봇 분야", value="로봇 분야")
    )
    assert only(result) == {"field": "research_field", "value": "로봇"}
    assert "의사면허" in result.notice


def test_groups_and_preferences():
    ai, robot = c("field", "인공지능", value="인공지능"), c("field", "로봇 분야", value="로봇")
    doctor = c("degree", "컴공 박사", level="박사", major="컴공")
    either = convert("인공지능 또는 로봇 분야 컴공 박사", ai, robot, doctor)
    assert either.required["op"] == "and" and either.notice is None
    assert [i["value"] for i in either.required["items"][0]["items"]] == ["인공지능", "로봇"]
    assert either.required["items"][1]["value"]["major"] == "컴퓨터공학"
    wanted = paper("KCI 논문 있으면", indexes=["KCI"], preferred=True)
    result = convert("컴공 박사, KCI 논문 있으면 우대", doctor, wanted)
    assert len(result.required["items"]) == 1 and result.preferred[0]["id"] == "p1"
    # 우대라고 말하지 않았으면 필수로 둔다.
    assert not convert("컴공 박사, KCI 논문 있으면", doctor, wanted).preferred


def test_over_five_years_includes_five_and_a_half():
    text = "회사에서 5년 넘게"
    career = c("career", text, workplace="산업체", years=5, op="초과")
    assert only(convert(text, career))["value"]["min_years"] == 5


def test_http(monkeypatch):
    answer = {"intent": "search", "op": "and", "conditions": [c("field", "로봇", value="로봇")]}
    request = httpx.Request("POST", "http://model")
    replies = {
        200: lambda *a, **k: httpx.Response(200, json={"message": {"content": json.dumps(answer)}}, request=request),
        502: lambda *a, **k: httpx.Response(200, json={"message": {"content": '{"intent": '}}, request=request),
        503: lambda *a, **k: httpx.Response(404, request=request),
    }
    client = TestClient(app)
    for status, reply in replies.items():
        monkeypatch.setattr(httpx, "post", reply)
        assert client.post("/extract", json={"content": "로봇"}).status_code == status

    def slow(*args, **kwargs):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(httpx, "post", slow)
    assert client.post("/extract", json={"content": "로봇"}).status_code == 504
    assert client.post("/extract", json={"content": "가" * 1001}).json()["required"] is None
