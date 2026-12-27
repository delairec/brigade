from dataclasses import dataclass

from brigade.system.validate_document import Field
from brigade.waves.unanswered_login import FINDINGS, UnansweredLogin

DOCUMENT_SCHEMA_VERSION = 1
FORGE_ACCOUNT_RECORD_SHAPE = {
    "schema_version": Field(kinds=(int,), values=(DOCUMENT_SCHEMA_VERSION,)),
    "unavailabilities_answered": Field(kinds=(int,)),
    "unanswered": Field(
        kinds=(list,),
        items=Field(
            kinds=(dict,), fields={"login": Field(kinds=(str,)), "finding": Field(kinds=(str,), values=FINDINGS)}
        ),
    ),
}


@dataclass(frozen=True)
class ForgeAccountRecord:
    unavailabilities_answered: int = 0
    unanswered: tuple[UnansweredLogin, ...] = ()

    @classmethod
    def from_document(cls, document: dict) -> "ForgeAccountRecord":
        return cls(
            unavailabilities_answered=document["unavailabilities_answered"],
            unanswered=tuple(UnansweredLogin.from_document(login) for login in document["unanswered"]),
        )

    def to_document(self) -> dict:
        return {
            "schema_version": DOCUMENT_SCHEMA_VERSION,
            "unavailabilities_answered": self.unavailabilities_answered,
            "unanswered": [login.to_document() for login in self.unanswered],
        }
