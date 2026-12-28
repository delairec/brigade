from itertools import groupby
from operator import itemgetter


def group_resume_notices(resumed: list[dict]) -> list[list[dict]]:
    return [list(waves) for _, waves in groupby(resumed, key=itemgetter("notice"))]
