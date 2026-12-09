from pydantic import BaseModel

class AnswerIn(BaseModel):
    question: str
    task_type: str | None = None   # optional hint: math, code, instruction, mc

class AnswerOut(BaseModel):
    route: str
    answer: str
    tokens_out: int
    seconds: float
