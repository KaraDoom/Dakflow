"""Questions that a business adds to its booking page or invitation, and the answers."""
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, Field, model_validator

from .errors import Problem

MOST = 15


class Question(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9]{1,12}$")
    label: str = Field(min_length=1, max_length=200)
    kind: Literal["text", "long", "choice", "many"] = "text"
    options: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default=[], max_length=20)
    required: bool = False

    @model_validator(mode="after")
    def tidy(self):
        self.label = " ".join(self.label.split())
        self.options = list(dict.fromkeys(" ".join(x.split()) for x in self.options)) if self.kind in ("choice", "many") else []
        if self.kind in ("choice", "many") and len(self.options) < 2:
            raise ValueError(f"Add two or more answers to “{self.label}”")
        return self


def _unique(questions: list[Question]) -> list[Question]:
    if len({q.id for q in questions}) < len(questions):
        raise ValueError("Two questions have the same id")
    return questions


Questions = Annotated[list[Question], Field(max_length=MOST), AfterValidator(_unique)]
Answers = Annotated[dict[Annotated[str, Field(max_length=12)], str | list[str]], Field(max_length=MOST)]


def read(questions: list[dict], given: dict) -> list[dict]:
    """The answers with their questions, so that later changes to the questions do not change them."""
    out = []
    for q in questions:
        value, wrong = given.get(q["id"]) or "", lambda text: Problem(text, field=f"answers.{q['id']}")
        if q["kind"] in ("choice", "many"):
            picked = list(dict.fromkeys(value if isinstance(value, list) else [value] if value else []))
            if any(x not in q["options"] for x in picked) or q["kind"] == "choice" and len(picked) > 1:
                raise wrong("Choose an answer from the list.")
            value = ", ".join(x for x in q["options"] if x in picked)
        else:
            value = value.strip() if isinstance(value, str) else ""
            if len(value) > (2000 if q["kind"] == "long" else 300):
                raise wrong("This answer is too long.")
        if q["required"] and not value:
            raise wrong("This needs an answer.")
        if value:
            out.append({"id": q["id"], "label": q["label"], "answer": value})
    return out


def web_link(value: str) -> str:
    """An https address that a visitor can be sent to."""
    value = value.strip()
    if not value:
        return ""
    try:
        parts = urlsplit(value)
        good = parts.scheme == "https" and "." in (parts.hostname or "") and not parts.username and not any(c.isspace() or c in '<>"\\' for c in value)
    except ValueError:
        good = False
    if not good:
        raise ValueError("Use a full link that starts with https://")
    return value


Link = Annotated[str, Field(max_length=500), AfterValidator(web_link)]
Color = Annotated[str, Field(pattern=r"^(#[0-9a-f]{6})?$")]
# How long before the start, in minutes. At most four, up to four weeks.
Reminders = Annotated[list[Annotated[int, Field(ge=10, le=40320)]], Field(max_length=4), AfterValidator(lambda v: sorted(set(v), reverse=True))]
