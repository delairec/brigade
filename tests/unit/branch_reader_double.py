from brigade.errors import BrigadeError
from brigade.git.read_branch_commits import RemoteReading


class BranchReaderDouble:
    def __init__(self, heads_by_repository: dict[str, dict[str, str]]):
        self.heads_by_repository = heads_by_repository
        self.readings: list[RemoteReading] = []

    def read(self, run_process, reading: RemoteReading) -> dict[str, str]:
        self.readings.append(reading)
        repository = str(reading.repository)
        if repository not in self.heads_by_repository:
            raise BrigadeError(f"{repository} does not answer")
        return self.heads_by_repository[repository]
