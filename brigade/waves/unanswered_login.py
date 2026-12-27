from dataclasses import dataclass

NOT_GIVEN = "token_not_given"
OUT_OF_REACH = "forge_out_of_reach"
REFUSED = "token_refused"
FINDINGS = (NOT_GIVEN, OUT_OF_REACH, REFUSED)


@dataclass(frozen=True)
class UnansweredLogin:
    login: str
    finding: str

    @classmethod
    def from_document(cls, document: dict) -> "UnansweredLogin":
        return cls(login=document["login"], finding=document["finding"])

    def to_document(self) -> dict:
        return {"login": self.login, "finding": self.finding}
