from pydantic import BaseModel

class AnswerIn(BaseModel):
    question: str
    task_type: str | None = None   # optional hint: math, code, instruction, mc
    options: list[str] | None = None   # multiple choice: the options, in order

class AnswerOut(BaseModel):
    route: str                     # the route whose answer this is
    answer: str
    tokens_out: int                # over every route run
    seconds: float
    routes: list[str] = []         # the routes run, in order (two when the router escalated)
    escalated: bool = False
    p_right: float | None = None   # the router's estimate that its first answer was right
