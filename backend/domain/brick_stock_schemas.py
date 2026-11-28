from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

RackCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class RecordSample(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    rack: RackCode
    good: Annotated[int, Field(ge=0)]
    bad: Annotated[int, Field(ge=0)]
    full: bool = False


class ReserveBricks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Code
    quantity: Annotated[int, Field(gt=0, le=2500)]
    racks: Annotated[list[RackCode], Field(min_length=1, max_length=20)]
