"""질문에서 채용 조건을 뽑는다. 모델은 말한 조건을 원문 인용과 함께 옮기기만 하고, 검증과 변환은 코드가 한다."""

import json
import os
import re

import httpx
from pydantic import BaseModel

MAX_LENGTH = 1000  # num_ctx를 넘으면 앞부분이 조용히 잘리므로 긴 글은 받지 않는다.


class Extracted(BaseModel):
    """required와 preferred는 backend의 app/first_search/contracts.py 규격을 따른다."""

    required: dict | None = None
    preferred: list[dict] = []
    notice: str | None = None


S = {"type": "string"}
NUMBER = {"anyOf": [{"type": "integer"}, {"type": "null"}]}
OP = {"enum": ["이상", "초과", "이하", "미만"]}


def _condition(kind, **props):
    props = {"type": {"const": kind}, "quote": S, **props, "preferred": {"type": "boolean"}}
    return {"type": "object", "properties": props, "required": list(props)}


SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"enum": ["search", "general"]},
        "op": {"enum": ["and", "or"]},
        "conditions": {
            "type": "array",
            "maxItems": 8,
            "items": {
                "anyOf": [
                    _condition("field", value=S),
                    _condition("group", value={"enum": ["인문", "이공"]}),
                    _condition(
                        "paper",
                        count=NUMBER,
                        op=OP,
                        years=NUMBER,
                        authors={"type": "array", "maxItems": 3, "items": {"enum": ["1저자", "교신저자", "주저자", "공동저자"]}},
                        indexes={"type": "array", "maxItems": 5, "items": {"enum": ["SCI", "SCIE", "SSCI", "A&HCI", "SCOPUS", "KCI", "유명학회"]}},
                    ),
                    _condition("degree", level={"enum": ["학사", "석사", "박사"]}, major={"anyOf": [S, {"type": "null"}]}),
                    _condition("career", workplace={"enum": ["대학", "산업체", "연구기관", "공공기관", "병원"]}, years=NUMBER, op=OP),
                    _condition("other"),
                ]
            },
        },
    },
    "required": ["intent", "op", "conditions"],
}

SYSTEM = """교수 채용 담당자의 말에서 지원자를 고르는 조건을 뽑는다. 말한 것만 빠짐없이 뽑고 숫자는 말한 그대로 적는다. 말하지 않은 숫자는 null이다. quote에는 그 조건을 말한 부분을 원문 그대로 옮긴다.
intent: search=지원자 찾기(표현할 수 없는 조건뿐이어도 사람을 찾으면 search), general=용어나 절차 등 그 밖의 말(conditions=[])
op: 조건들이 "또는", "이거나"로 이어지면 or, 아니면 and
type: field=모집 분야나 연구 분야, group=인문계열 또는 이공계열, paper=논문, degree=학위(전공은 major에 넣고 field로 만들지 않는다), career=근무 경력(회사, 기업은 산업체), other=면허, 자격증, 성격, 제외 조건 등 나머지
preferred: "우대", "있으면 좋겠다"고 말한 조건만 true"""


def _c(kind, quote, preferred=False, **values):
    return {"type": kind, "quote": quote, **values, "preferred": preferred}


SHOTS = [
    ("물리학 박사인 지원자 알려줘", "search", "and", [_c("degree", "물리학 박사", level="박사", major="물리학")]),
    (
        "반도체 분야에서 최근 4년간 SCOPUS 학술지에 1저자로 논문 낸 사람",
        "search",
        "and",
        [
            _c("field", "반도체 분야", value="반도체"),
            _c("paper", "최근 4년간 SCOPUS 학술지에 1저자로 논문 낸", count=None, op="이상", years=4, authors=["1저자"], indexes=["SCOPUS"]),
        ],
    ),
    (
        "인문계열 중에 주저자 논문 6편 넘게 쓴 사람, 병원 경력 3년 이상이면 우대",
        "search",
        "and",
        [
            _c("group", "인문계열", value="인문"),
            _c("paper", "주저자 논문 6편 넘게 쓴", count=6, op="초과", years=None, authors=["주저자"], indexes=[]),
            _c("career", "병원 경력 3년 이상", True, workplace="병원", years=3, op="이상"),
        ],
    ),
    (
        "화학 석사이거나 최근 5년 안에 유명학회 1저자 논문이 있는 지원자",
        "search",
        "or",
        [
            _c("degree", "화학 석사", level="석사", major="화학"),
            _c("paper", "최근 5년 안에 유명학회 1저자 논문이 있는", count=None, op="이상", years=5, authors=["1저자"], indexes=["유명학회"]),
        ],
    ),
    ("수학 또는 통계학 분야 지원자", "search", "or", [_c("field", "수학", value="수학"), _c("field", "통계학 분야", value="통계학")]),
    ("약사면허 있고 친절한 지원자 있어?", "search", "and", [_c("other", "약사면허 있고"), _c("other", "친절한")]),
    ("교신저자랑 공동저자는 뭐가 달라?", "general", "and", []),
]

ALIAS = {"컴공": "컴퓨터공학", "AI": "인공지능", "DB": "데이터베이스"}
KOREAN = {1: "한", 2: "두", 3: "세", 4: "네", 5: "다섯"}
EXCLUDES = re.compile(r"제외|빼고|아닌|없는|말고")
PREFERS = re.compile(r"우대|선호|가산|으면\s*좋|이면\s*좋")
EITHER = re.compile(r"또는|혹은|거나|이나\s")
REFINES = re.compile(r"그\s?중|이\s?중에|거기서|앞\s?결과|방금")
HELP = "예를 들어 '최근 3년 내 KCI 논문 3편 이상인 지원자'처럼 분야, 계열, 논문, 학위, 경력으로 적어 주세요."


class Unsupported(ValueError):
    """말한 조건을 검색 조건으로 옮길 수 없다. 메시지는 사용자에게 보여 줄 이유다."""


def run(content: str) -> Extracted:
    if len(content) > MAX_LENGTH:
        return Extracted(notice=f"질문이 너무 깁니다. {MAX_LENGTH:,}자 이내로 줄여 주세요.")
    return convert(_ask(content), content)


def _ask(content: str) -> dict:
    messages = [{"role": "system", "content": SYSTEM}]
    for question, intent, op, conditions in SHOTS:
        answer = json.dumps({"intent": intent, "op": op, "conditions": conditions}, ensure_ascii=False)
        messages += [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
    base = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1").rstrip("/").removesuffix("/v1")
    response = httpx.post(
        f"{base}/api/chat",  # /v1 호환 API에서는 num_ctx를 정할 수 없어 Ollama 기본 API를 쓴다.
        timeout=httpx.Timeout(45, connect=3),
        json={
            "model": os.getenv("LLM_MODEL", "qwen3:8b"),
            "stream": False,
            "think": False,
            "format": SCHEMA,
            "keep_alive": "30m",
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 800},
            "messages": [*messages, {"role": "user", "content": content}],
        },
    )
    response.raise_for_status()
    return json.loads(response.json()["message"]["content"])


def _squash(text: str) -> str:
    return re.sub(r"\s", "", text)


def _number(value, unit, quote, said):
    """모델이 적은 수가 원문에 단위와 함께 있어야 한다. 모델이 빠뜨린 수는 인용에서 찾는다."""
    if value is None:
        found = re.search(rf"(\d+)(?:{unit})", quote)
        return int(found[1]) if found else None
    word = rf"|{KOREAN[value]}" if value in KOREAN else ""
    if not re.search(rf"(?<!\d)(?:{value}{word})(?:{unit})", said):
        raise Unsupported("숫자를 원문에서 확인하지 못했습니다")
    return value


def _minimum(value, op):
    if op not in ("이상", "초과"):
        raise Unsupported("'이하'와 '미만'은 아직 검색할 수 없습니다")
    return value + (op == "초과")


def _paper(c, quote, said):
    years = _number(c["years"], "개?년", quote, said)
    count = _number(c["count"], "편|건|개(?!년|월)", quote, said)
    count = 1 if count is None else _minimum(count, c["op"])
    if years is not None and not 1 <= years <= 100:
        raise Unsupported("기간은 '최근 3년'처럼 적어 주세요")
    if count < 1:
        raise Unsupported("논문 수는 1편 이상이어야 합니다")
    named = set(re.findall(r"SCIE|SSCI|SCI|A&HCI|SCOPUS|KCI", said.upper()))
    indexes = list(dict.fromkeys(c["indexes"]))
    if any(i not in named for i in indexes if i != "유명학회") or ("유명학회" in indexes and "학회" not in said):
        raise Unsupported("학술지 구분을 원문에서 확인하지 못했습니다")
    authors = []
    for author in c["authors"]:
        if author not in said and not (author == "1저자" and "일저자" in said):
            raise Unsupported("저자 구분을 원문에서 확인하지 못했습니다")
        authors += ["1저자", "교신저자"] if author == "주저자" else [author]
    authors = list(dict.fromkeys(authors))

    if "유명학회" in indexes:
        if indexes != ["유명학회"] or authors != ["1저자"] or years is None:
            raise Unsupported("유명학회 논문은 1저자와 기간을 함께 적어야 검색할 수 있습니다")
        return {"field": "top_first_author_count", "operator": "gte", "value": count, "years": years}
    if "SCI" in indexes:
        # SCI가 어디까지인지 정해지지 않아 SCIE로 바꾸지 않는다. 카드에 확인 불가로 표시된다.
        if len(indexes) > 1 or authors or years:
            raise Unsupported("'SCI'의 범위가 분명하지 않습니다. SCIE, SSCI처럼 적어 주세요")
        return {"field": "sci_paper_count", "operator": "gte", "value": count}
    if indexes == ["SCIE"] and authors == ["1저자"] and years:
        return {"field": "scie_first_author_count", "operator": "gte", "value": count, "years": years}
    rule = {"field": "paper_count", "operator": "gte", "value": {"min_count": count, "authors": authors, "indexes": indexes}}
    return rule | ({"years": years} if years else {})


def _rule(c, said):
    quote, kind = _squash(c["quote"]), c["type"]
    if not quote or quote not in said:
        raise Unsupported("원문에서 확인하지 못했습니다")
    if kind == "other":
        raise Unsupported("검색할 수 있는 정보가 아닙니다")
    if EXCLUDES.search(quote):
        raise Unsupported("제외 조건은 아직 검색할 수 없습니다")
    if kind == "field":
        value = re.sub(r"\s*(분야|전공|쪽|지원자)$", "", c["value"].strip())
        if not value or _squash(value) not in said:
            raise Unsupported("분야를 원문에서 확인하지 못했습니다")
        return {"field": "research_field", "operator": "eq", "value": ALIAS.get(value, value)}
    if kind == "group":
        if c["value"] not in quote:
            raise Unsupported("계열을 원문에서 확인하지 못했습니다")
        return {"field": "field_group", "operator": "eq", "value": {"group": c["value"]}}
    if kind == "paper":
        return _paper(c, quote, said)
    if kind == "degree":
        major = (c["major"] or "").strip()
        if not major or _squash(major) not in said:
            raise Unsupported("학위는 전공과 함께 적어 주세요")
        if c["level"] not in quote or "이상" in quote:
            raise Unsupported("학위는 '박사'처럼 하나로 적어 주세요")
        return {"field": "degree", "operator": "eq", "value": {"level": c["level"], "major": ALIAS.get(major, major)}}
    years = _number(c["years"], "개?년", quote, said)
    if years is None:
        years = 1
    else:
        _minimum(years, c["op"])  # 연수는 정수라 '5년 넘게'를 6년으로 올리면 5년 반이 빠진다. 5년 이상으로 센다.
    if not 1 <= years <= 100:
        raise Unsupported("경력은 1년 이상으로 적어 주세요")
    return {"field": "career", "operator": "gte", "value": {"workplace": c["workplace"], "min_years": years}}


def convert(raw: dict, content: str) -> Extracted:
    if raw["intent"] != "search":
        return Extracted(notice=f"지금은 지원자를 찾는 질문에만 답할 수 있습니다. {HELP}")
    said, required, preferred, notes = _squash(content), [], [], []
    for c in raw["conditions"]:
        try:
            rule = _rule(c, said)
        except Unsupported as why:
            notes.append(f"'{c['quote'].strip()}' 조건은 넣지 못했습니다: {why}.")
            continue
        target = preferred if c["preferred"] and PREFERS.search(content) else required
        if rule not in target:
            target.append(rule)
    if not required:
        return Extracted(notice=" ".join([*notes, f"필수 조건을 찾지 못했습니다. {HELP}"]))

    if PREFERS.search(content) and not preferred:
        notes.append("우대 조건을 구분하지 못했습니다. 필수 조건에 들어갔는지 확인해 주세요.")
    either = EITHER.search(content)
    op = "or" if either and raw["op"] == "or" else "and"
    fields = [r for r in required if r["field"] == "research_field"]
    alternatives = op == "and" and len(fields) > 1  # 분야끼리의 '또는'은 아래에서 묶는다.
    if either and len(fields) < len(required) and not alternatives and (len(required) > 2 or op == "and"):
        notes.append("'또는'으로 묶인 범위가 맞는지 카드에서 확인해 주세요.")
    if REFINES.search(content):
        notes.append("앞 결과에서 좁히기는 아직 지원하지 않아 전체 지원서에서 새로 검색합니다.")

    for n, rule in enumerate(required, 1):
        rule["id"] = f"k{n}"
    for n, rule in enumerate(preferred, 1):
        rule["id"] = f"p{n}"
    # 지원서의 모집 분야는 하나뿐이라 여러 분야를 모두 만족할 수 없다.
    if alternatives:
        rest = [r for r in required if r not in fields]
        required = [{"op": "or", "items": fields}, *rest]
    return Extracted(required={"op": op, "items": required}, preferred=preferred, notice=" ".join(notes) or None)
