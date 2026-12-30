from tests.unit.forge_double import ForgeDouble


def create_required_checks_forge(required_by_branch: dict[str, list[str]], **answers: object) -> ForgeDouble:
    return ForgeDouble(
        {
            "list_required_checks": lambda request: {
                "schema_version": 1,
                "checks": required_by_branch.get(request["branch"], []),
            },
            **{operation: lambda request, answer=answer: answer for operation, answer in answers.items()},
        }
    )
