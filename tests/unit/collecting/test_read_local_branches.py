from brigade.collecting.read_local_branches import LocalBranches, read_local_branches
from brigade.registry.read_projects import read_projects
from tests.unit.collectors.scan_fixtures import (
    LOCAL_BRANCHES_LISTING,
    ScanCollectorTestCase,
    create_equipment,
    create_forge,
)

MERGED = {"number": 4, "head": "task/w1/B1", "state": "merged", "head_sha": "b4", "base": "integration/tides"}
OPEN = {"number": 5, "head": "task/w1/B2", "state": "open", "head_sha": "f5", "base": "integration/tides"}
CLOSED = {"number": 6, "head": "feat/x", "state": "closed", "head_sha": "c6", "base": "main"}


class ReadLocalBranchesTest(ScanCollectorTestCase):
    def test_should_tell_the_stale_branches_from_those_heading_no_pull_request_in_any_state(self):
        # Arrange
        self.register_oak()
        self.processes.answer(LOCAL_BRANCHES_LISTING, stdout="task/w1/B1\ntask/w1/B2\nspike\nfeat/x\n")
        oak = read_projects(self.runtime)[0]
        forge = create_forge([MERGED, OPEN, CLOSED])

        # Act
        branches = read_local_branches(oak, create_equipment(forge), self.runtime)

        # Assert
        self.assertEqual(
            branches,
            LocalBranches(
                stale=(
                    {"branch": "task/w1/B1", "pull_requests": [MERGED]},
                    {"branch": "feat/x", "pull_requests": [CLOSED]},
                ),
                unproposed=("spike",),
            ),
        )
