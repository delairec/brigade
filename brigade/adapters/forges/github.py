import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit

from brigade.errors import CommandFailed, PullRequestCompareFailed
from brigade.git.push_files_to_remote import FilesPush, push_files_to_remote
from brigade.runtime import Runtime
from brigade.system.delete_path import delete_path
from brigade.system.run_process import EVERY_EXIT_CODE, ProcessRequest
from brigade.system.write_text_file import write_text_file

HOST = "github.com"
PROBE_DIRECTORY = "/"
PROBE_TIMEOUT_S = 10.0
DOCUMENT_SCHEMA_VERSION = 1
AUTHENTICATION_VARIABLE = "GH_TOKEN"
NO_ACCOUNT = {}
REFUSED_TOKEN_ERRORS = ("HTTP 401", "HTTP 403")
RATE_LIMIT_ERROR = "rate limit"
PUBLICATION_TIMEOUT_S = 60.0
BODY_FROM_STDIN = "-"
PUBLIC_VISIBILITY = "PUBLIC"
URL_SEPARATOR = "/"
MILESTONES_PATH = "repos/{owner}/{repo}/milestones"
MILESTONES_OF_EVERY_STATE = f"{MILESTONES_PATH}?state=all"
PULL_REQUEST_FIELDS = "number,state,headRefOid,baseRefName,reviewDecision,statusCheckRollup,updatedAt"
PULL_REQUEST_DETAIL_FIELDS = "number,title,body,headRefName,headRefOid,statusCheckRollup"
PULL_REQUESTS_QUERY = """query($owner: String!, $name: String!, $states: [PullRequestState!], $endCursor: String) {
  repository(owner: $owner, name: $name) {
    pullRequests(first: 100, after: $endCursor, states: $states, orderBy: {field: CREATED_AT, direction: DESC}) {
      nodes {
        number title headRefName headRefOid baseRefName state isDraft reviewDecision
        reviews { totalCount }
        author { login }
        commits(last: 1) {
          nodes { commit { statusCheckRollup { contexts(first: 100) {
            nodes { __typename ... on CheckRun { name conclusion } ... on StatusContext { context state } }
          } } } }
        }
      }
      pageInfo { hasNextPage endCursor }
    }
  }
}"""
EVERY_STATE = "all"
LISTING_TIMEOUT_S = 600.0
COMPARE_PATH = "repos/{owner}/{repo}/compare"
COMMIT_STATUS_TYPE = "StatusContext"
UNREPORTED_STATE = "EXPECTED"
CONCLUSIONS_OF_COMMIT_STATES = {"SUCCESS": "success", "FAILURE": "failure", "ERROR": "failure", "PENDING": "pending"}
PENDING_CONCLUSION = "pending"
COMPLETED_STATUS = "completed"
NOT_FOUND_ERROR = "HTTP 404"
RULES_OUT_OF_THE_PLAN_ERROR = "make this repository public to enable this feature"
RULES_PATH = "repos/{owner}/{repo}/rules/branches"
BRANCHES_PATH = "repos/{owner}/{repo}/branches"
COMMITS_PATH = "repos/{owner}/{repo}/commits"
WORKFLOW_RUNS_PATH = "repos/{owner}/{repo}/actions/runs"
REQUIRED_CHECKS_RULE = "required_status_checks"
ACTIONS_JOB_PATH = re.compile(r"/[^/]+/[^/]+/actions/runs/\d+/job/(?P<job>\d+)")
JOBS_PATH = "repos/{owner}/{repo}/actions/jobs"
REVIEW_EVENTS = {"approve": "APPROVE", "request_changes": "REQUEST_CHANGES"}
REVIEW_THREADS_QUERY = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    pullRequest(number: $number) {
      reviewThreads(first: 100) {
        nodes { id isResolved path line comments(first: 1) { nodes { author { login } body } } }
      }
    }
  }
}"""
CHECK_CONTEXTS = """statusCheckRollup { contexts(first: 100) {
  nodes {
    __typename
    ... on CheckRun { name conclusion completedAt detailsUrl }
    ... on StatusContext { context state completedAt: createdAt detailsUrl: targetUrl }
  }
} }"""
OPEN_CHECK_RUNS_QUERY = f"""query($owner: String!, $name: String!, $endCursor: String) {{
  repository(owner: $owner, name: $name) {{
    pullRequests(first: 100, after: $endCursor, states: [OPEN]) {{
      nodes {{
        number headRefName baseRefName updatedAt
        commits(last: 1) {{ nodes {{ commit {{ oid {CHECK_CONTEXTS} }} }} }}
      }}
      pageInfo {{ hasNextPage endCursor }}
    }}
  }}
}}"""
BRANCH_CHECK_RUNS_QUERY = f"""query($owner: String!, $name: String!, $branch: String!) {{
  repository(owner: $owner, name: $name) {{
    ref(qualifiedName: $branch) {{ target {{ ... on Commit {{ oid {CHECK_CONTEXTS} }} }} }}
  }}
}}"""
BRANCH_REF_PREFIX = "refs/heads/"
GIST_HOST = "https://gist.github.com"
RAW_GIST_HOST = "https://gist.githubusercontent.com"
GIST_DESCRIPTION_FILE = "captures.md"
GIST_CLONE = "gist.git"
NO_REPLY_EMAIL_DOMAIN = "users.noreply.github.com"
GH_CREDENTIAL_HELPER = "!gh auth git-credential"
THREAD_REPLY_MUTATION = """mutation($thread: ID!, $body: String!) {
  addPullRequestReviewThreadReply(input: {pullRequestReviewThreadId: $thread, body: $body}) { comment { id } }
}"""


def _read_active_account(hosts_document: str) -> dict:
    try:
        accounts = json.loads(hosts_document)["hosts"][HOST]
    except (ValueError, KeyError, TypeError):
        return NO_ACCOUNT
    return next((account for account in accounts if account.get("active")), NO_ACCOUNT)


def _is_token_refused(error: str) -> bool:
    return error.startswith(REFUSED_TOKEN_ERRORS) and RATE_LIMIT_ERROR not in error


def read_login_environment(request: dict, runtime: Runtime) -> dict:
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", "auth", "token", "--hostname", HOST, "--user", request["login"]),
            cwd=PROBE_DIRECTORY,
            timeout_s=PROBE_TIMEOUT_S,
            acceptable_exit_codes=EVERY_EXIT_CODE,
        )
    )
    token = record.stdout.strip() if record.exit_code == 0 else ""
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "environment": {AUTHENTICATION_VARIABLE: token} if token else None,
    }


def describe_account(request: dict, runtime: Runtime) -> dict:
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", "auth", "status", "--active", "--hostname", HOST, "--json", "hosts"),
            cwd=PROBE_DIRECTORY,
            timeout_s=PROBE_TIMEOUT_S,
            acceptable_exit_codes=EVERY_EXIT_CODE,
            environment=request["environment"],
        )
    )
    account = _read_active_account(record.stdout) if record.exit_code == 0 else NO_ACCOUNT
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "login": account.get("login") or None,
        "refused": _is_token_refused(account.get("error", "")),
    }


def _publish(request: dict, runtime: Runtime, argv: tuple[str, ...], environment: dict) -> str:
    record = runtime.run_process(
        ProcessRequest(
            argv=(*argv, "--title", request["title"], "--body-file", BODY_FROM_STDIN),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            stdin=request["body"],
            environment=environment,
        )
    )
    return record.stdout.strip()


def _describe_milestone(milestone: str | None) -> tuple[str, ...]:
    if milestone is None:
        return ()
    return ("--milestone", milestone)


def open_pull_request(request: dict, runtime: Runtime) -> dict:
    url = _publish(
        request,
        runtime,
        (
            "gh",
            "pr",
            "create",
            "--base",
            request["base"],
            "--head",
            request["branch"],
            *_describe_milestone(request["milestone"]),
        ),
        request["environment"],
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "url": url, "number": int(url.rsplit(URL_SEPARATOR, 1)[1])}


def _create_gist(request: dict, runtime: Runtime, description: Path) -> list[str]:
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", "gist", "create", "--public", "--desc", request["description"], str(description)),
            cwd=str(description.parent),
            timeout_s=PUBLICATION_TIMEOUT_S,
            environment=request["environment"],
        )
    )
    return urlsplit(record.stdout.strip()).path.strip(URL_SEPARATOR).split(URL_SEPARATOR)


def _remove_clone(clone: Path) -> None:
    if clone.exists():
        delete_path(clone)


def host_images(request: dict, runtime: Runtime) -> dict:
    images = [Path(file) for file in request["files"]]
    directory = images[0].parent
    description = directory / GIST_DESCRIPTION_FILE
    write_text_file(description, f"{request['description']}\n")
    login, gist = _create_gist(request, runtime, description)
    clone = directory / GIST_CLONE
    _remove_clone(clone)
    try:
        push_files_to_remote(
            runtime.run_process,
            FilesPush(
                remote=f"{GIST_HOST}/{gist}.git",
                clone=clone,
                tree=directory,
                files=(GIST_DESCRIPTION_FILE, *(image.name for image in images)),
                message=request["description"],
                author_name=login,
                author_email=f"{login}@{NO_REPLY_EMAIL_DOMAIN}",
                credential_helper=GH_CREDENTIAL_HELPER,
                environment=request["environment"],
            ),
        )
    finally:
        _remove_clone(clone)
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "urls": [f"{RAW_GIST_HOST}/{login}/{gist}/raw/{image.name}" for image in images],
    }


def open_issue(request: dict, runtime: Runtime) -> dict:
    url = _publish(request, runtime, ("gh", "issue", "create"), request["environment"])
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "url": url}


def _ask_milestones_api(request: dict, runtime: Runtime, arguments: tuple[str, ...]) -> str:
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", "api", *arguments),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            environment=request["environment"],
        )
    )
    return record.stdout


def list_milestones(request: dict, runtime: Runtime) -> dict:
    titles = _ask_milestones_api(request, runtime, ("--paginate", MILESTONES_OF_EVERY_STATE, "--jq", ".[].title"))
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "titles": titles.splitlines()}


def create_milestone(request: dict, runtime: Runtime) -> dict:
    _ask_milestones_api(request, runtime, ("--method", "POST", MILESTONES_PATH, "-f", f"title={request['title']}"))
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


def _ask_gh(request: dict, runtime: Runtime, arguments: tuple[str, ...]) -> str:
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", *arguments),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            environment=request["environment"],
        )
    )
    return record.stdout


def approve_pull_request(request: dict, runtime: Runtime) -> dict:
    _ask_gh(request, runtime, ("pr", "review", str(request["number"]), "--approve"))
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


def merge_pull_request(request: dict, runtime: Runtime) -> dict:
    _ask_gh(
        request,
        runtime,
        ("pr", "merge", str(request["number"]), f"--{request['method']}", "--match-head-commit", request["head"]),
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


def _is_commit_status(check: dict) -> bool:
    return check["__typename"] == COMMIT_STATUS_TYPE


def _list_reported_checks(status_check_rollup: list) -> list[dict]:
    return [
        check for check in status_check_rollup if not (_is_commit_status(check) and check["state"] == UNREPORTED_STATE)
    ]


def _describe_check(check: dict) -> dict:
    if _is_commit_status(check):
        return {"name": check["context"], "conclusion": CONCLUSIONS_OF_COMMIT_STATES[check["state"]]}
    return {"name": check["name"], "conclusion": (check["conclusion"] or PENDING_CONCLUSION).lower()}


def _describe_checks(status_check_rollup: list) -> list[dict]:
    return [_describe_check(check) for check in _list_reported_checks(status_check_rollup)]


def _describe_dated_checks(status_check_rollup: list) -> list[dict]:
    return [
        {
            **_describe_check(check),
            "completed_at": check["startedAt"] if _is_commit_status(check) else check["completedAt"],
        }
        for check in _list_reported_checks(status_check_rollup)
    ]


def _describe_review(review_decision: str | None) -> str | None:
    if not review_decision:
        return None
    return review_decision.lower()


def _read_login(author: dict | None) -> str | None:
    if author is None:
        return None
    return author["login"]


def _read_check_contexts(pull_request: dict) -> list:
    rollup = pull_request["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
    if rollup is None:
        return []
    return rollup["contexts"]["nodes"]


def _describe_listed_pull_request(pull_request: dict) -> dict:
    return {
        "number": pull_request["number"],
        "title": pull_request["title"],
        "head": pull_request["headRefName"],
        "head_sha": pull_request["headRefOid"],
        "base": pull_request["baseRefName"],
        "state": pull_request["state"].lower(),
        "author": _read_login(pull_request["author"]),
        "draft": pull_request["isDraft"],
        "review": _describe_review(pull_request["reviewDecision"]),
        "reviews": pull_request["reviews"]["totalCount"],
        "checks": _describe_checks(_read_check_contexts(pull_request)),
    }


def _describe_states(state: str) -> tuple[str, ...]:
    if state == EVERY_STATE:
        return ()
    return ("-f", f"states[]={state.upper()}")


def _build_listing_argv(state: str) -> tuple[str, ...]:
    return (
        "gh",
        "api",
        "graphql",
        "--paginate",
        "--slurp",
        "-F",
        "owner={owner}",
        "-F",
        "name={repo}",
        *_describe_states(state),
        "-f",
        f"query={PULL_REQUESTS_QUERY}",
    )


def list_pull_requests(request: dict, runtime: Runtime) -> dict:
    record = runtime.run_process(
        ProcessRequest(
            argv=_build_listing_argv(request["state"]),
            cwd=request["repository"],
            timeout_s=LISTING_TIMEOUT_S,
            environment=request["environment"],
        )
    )
    pages = json.loads(record.stdout)
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "pull_requests": [
            _describe_listed_pull_request(pull_request)
            for page in pages
            for pull_request in page["data"]["repository"]["pullRequests"]["nodes"]
        ],
    }


def _build_head_listing_arguments(branch: str) -> tuple[str, ...]:
    return ("pr", "list", "--head", branch, "--state", "all", "--limit", "1", "--json", PULL_REQUEST_FIELDS)


def _describe_found_pull_request(pull_request: dict, behind_by: str) -> dict:
    return {
        "number": pull_request["number"],
        "state": pull_request["state"].lower(),
        "checks": _describe_dated_checks(pull_request["statusCheckRollup"]),
        "review": _describe_review(pull_request["reviewDecision"]),
        "behind": int(behind_by) > 0,
        "head": pull_request["headRefOid"],
        "base": pull_request["baseRefName"],
        "updated_at": pull_request["updatedAt"],
    }


def _compare_to_base(request: dict, runtime: Runtime, pull_request: dict) -> str:
    base = pull_request["baseRefName"]
    try:
        return _ask_gh(
            request, runtime, ("api", f"{COMPARE_PATH}/{base}...{pull_request['headRefOid']}", "--jq", ".behind_by")
        )
    except CommandFailed as failure:
        raise PullRequestCompareFailed(base, failure) from failure


def find_pull_request(request: dict, runtime: Runtime) -> dict:
    found = json.loads(_ask_gh(request, runtime, _build_head_listing_arguments(request["branch"])))
    if not found:
        return {"schema_version": DOCUMENT_SCHEMA_VERSION, "pull_request": None}
    pull_request = found[0]
    behind_by = _compare_to_base(request, runtime, pull_request)
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "pull_request": _describe_found_pull_request(pull_request, behind_by),
    }


def read_pull_request(request: dict, runtime: Runtime) -> dict:
    pull_request = json.loads(
        _ask_gh(request, runtime, ("pr", "view", str(request["number"]), "--json", PULL_REQUEST_DETAIL_FIELDS))
    )
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "pull_request": {
            "number": pull_request["number"],
            "title": pull_request["title"],
            "body": pull_request["body"],
            "head": pull_request["headRefName"],
            "head_sha": pull_request["headRefOid"],
            "checks": _describe_checks(pull_request["statusCheckRollup"]),
        },
    }


def post_review(request: dict, runtime: Runtime) -> dict:
    runtime.run_process(
        ProcessRequest(
            argv=(
                "gh",
                "api",
                f"repos/{{owner}}/{{repo}}/pulls/{request['number']}/reviews",
                "--method",
                "POST",
                "-f",
                f"event={REVIEW_EVENTS[request['event']]}",
                "-f",
                f"commit_id={request['commit']}",
                "-F",
                "body=@-",
            ),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            stdin=request["body"],
            environment=request["environment"],
        )
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


def _name_actions_job(link: str | None) -> str | None:
    if link is None:
        return None
    job_path = ACTIONS_JOB_PATH.fullmatch(urlsplit(link).path)
    return None if job_path is None else job_path["job"]


def _read_check_log(request: dict, runtime: Runtime, name: str, link: str) -> dict:
    job = _name_actions_job(link)
    if job is None:
        return {"name": name, "tail": None}
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", "api", f"{JOBS_PATH}/{job}/logs", "--allow-escape-sequences"),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            acceptable_exit_codes=EVERY_EXIT_CODE,
            environment=request["environment"],
        )
    )
    if record.exit_code != 0:
        return {"name": name, "tail": None, "unreadable": True}
    return {"name": name, "tail": "\n".join(record.stdout.splitlines()[-request["lines"] :])}


def read_check_logs(request: dict, runtime: Runtime) -> dict:
    links = {
        check["name"]: check["link"]
        for check in json.loads(
            _ask_gh(request, runtime, ("pr", "checks", str(request["number"]), "--json", "name,link"))
        )
    }
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "logs": [_read_check_log(request, runtime, name, links[name]) for name in request["checks"]],
    }


def _describe_review_thread(thread: dict) -> dict:
    comment = thread["comments"]["nodes"][0]
    return {
        "id": thread["id"],
        "file": thread["path"],
        "line": thread["line"],
        "author": _read_login(comment["author"]),
        "body": comment["body"],
    }


def list_review_threads(request: dict, runtime: Runtime) -> dict:
    page = json.loads(
        _ask_gh(
            request,
            runtime,
            (
                "api",
                "graphql",
                "-F",
                "owner={owner}",
                "-F",
                "name={repo}",
                "-F",
                f"number={request['number']}",
                "-f",
                f"query={REVIEW_THREADS_QUERY}",
            ),
        )
    )
    threads = page["data"]["repository"]["pullRequest"]["reviewThreads"]["nodes"]
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "threads": [_describe_review_thread(thread) for thread in threads if not thread["isResolved"]],
    }


def reply_review_thread(request: dict, runtime: Runtime) -> dict:
    _ask_gh(
        request,
        runtime,
        (
            "api",
            "graphql",
            "-f",
            f"thread={request['thread']}",
            "-f",
            f"body={request['body']}",
            "-f",
            f"query={THREAD_REPLY_MUTATION}",
        ),
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


def rewrite_pull_request_body(request: dict, runtime: Runtime) -> dict:
    runtime.run_process(
        ProcessRequest(
            argv=("gh", "pr", "edit", str(request["number"]), "--body-file", BODY_FROM_STDIN),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            stdin=request["body"],
            environment=request["environment"],
        )
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


@dataclass(frozen=True)
class _CheckedHead:
    pull_request: int | None
    branch: str
    base: str | None
    updated_at: str | None
    commit: dict


def _describe_head_checks(head: _CheckedHead) -> list[dict]:
    rollup = head.commit["statusCheckRollup"]
    contexts = [] if rollup is None else rollup["contexts"]["nodes"]
    return [
        {
            "pull_request": head.pull_request,
            "branch": head.branch,
            "base": head.base,
            "head": head.commit["oid"],
            **_describe_check(context),
            "completed_at": context["completedAt"],
            "link": context["detailsUrl"],
        }
        for context in _list_reported_checks(contexts)
    ]


def _read_open_head(pull_request: dict) -> _CheckedHead:
    return _CheckedHead(
        pull_request=pull_request["number"],
        branch=pull_request["headRefName"],
        base=pull_request["baseRefName"],
        updated_at=pull_request["updatedAt"],
        commit=pull_request["commits"]["nodes"][0]["commit"],
    )


def _list_open_heads(request: dict, runtime: Runtime) -> list[_CheckedHead]:
    record = runtime.run_process(
        ProcessRequest(
            argv=(
                "gh",
                "api",
                "graphql",
                "--paginate",
                "--slurp",
                "-F",
                "owner={owner}",
                "-F",
                "name={repo}",
                "-f",
                f"query={OPEN_CHECK_RUNS_QUERY}",
            ),
            cwd=request["repository"],
            timeout_s=LISTING_TIMEOUT_S,
            environment=request["environment"],
        )
    )
    return [
        _read_open_head(pull_request)
        for page in json.loads(record.stdout)
        for pull_request in page["data"]["repository"]["pullRequests"]["nodes"]
    ]


def _list_branch_head(request: dict, runtime: Runtime) -> list[_CheckedHead]:
    page = json.loads(
        _ask_gh(
            request,
            runtime,
            (
                "api",
                "graphql",
                "-F",
                "owner={owner}",
                "-F",
                "name={repo}",
                "-f",
                f"branch={BRANCH_REF_PREFIX}{request['branch']}",
                "-f",
                f"query={BRANCH_CHECK_RUNS_QUERY}",
            ),
        )
    )
    ref = page["data"]["repository"]["ref"]
    if ref is None:
        return []
    return [_CheckedHead(pull_request=None, branch=request["branch"], base=None, updated_at=None, commit=ref["target"])]


def _describe_open_head(head: _CheckedHead) -> dict:
    return {
        "number": head.pull_request,
        "branch": head.branch,
        "base": head.base,
        "head": head.commit["oid"],
        "updated_at": head.updated_at,
    }


def list_check_runs(request: dict, runtime: Runtime) -> dict:
    open_heads = _list_open_heads(request, runtime)
    heads = [*open_heads, *_list_branch_head(request, runtime)]
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "pull_requests": [_describe_open_head(head) for head in open_heads],
        "check_runs": [check_run for head in heads for check_run in _describe_head_checks(head)],
    }


def _list_checks_of_the_rules(request: dict, runtime: Runtime, branch: str) -> list[str]:
    try:
        pages = json.loads(_ask_gh(request, runtime, ("api", "--paginate", "--slurp", f"{RULES_PATH}/{branch}")))
    except CommandFailed as failure:
        if RULES_OUT_OF_THE_PLAN_ERROR in str(failure):
            return []
        raise
    return [
        check["context"]
        for page in pages
        for rule in page
        if rule["type"] == REQUIRED_CHECKS_RULE
        for check in rule["parameters"][REQUIRED_CHECKS_RULE]
    ]


def _list_checks_of_the_older_protection(request: dict, runtime: Runtime, branch: str) -> list[str]:
    try:
        summary = json.loads(_ask_gh(request, runtime, ("api", f"{BRANCHES_PATH}/{branch}")))
    except CommandFailed as failure:
        if NOT_FOUND_ERROR in str(failure):
            return []
        raise
    return summary["protection"][REQUIRED_CHECKS_RULE]["contexts"]


def list_required_checks(request: dict, runtime: Runtime) -> dict:
    branch = quote(request["branch"], safe="")
    checks = [
        *_list_checks_of_the_rules(request, runtime, branch),
        *_list_checks_of_the_older_protection(request, runtime, branch),
    ]
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "checks": list(dict.fromkeys(checks))}


def _is_any_run_uncompleted(request: dict, runtime: Runtime, path: str, statuses: str) -> bool:
    listed = _ask_gh(request, runtime, ("api", "--paginate", path, "--jq", statuses))
    return any(status != COMPLETED_STATUS for status in listed.splitlines())


def read_running_jobs(request: dict, runtime: Runtime) -> dict:
    commit = request["commit"]
    running = _is_any_run_uncompleted(
        request, runtime, f"{COMMITS_PATH}/{commit}/check-runs?per_page=100", ".check_runs[].status"
    ) or _is_any_run_uncompleted(
        request, runtime, f"{WORKFLOW_RUNS_PATH}?head_sha={commit}&per_page=100", ".workflow_runs[].status"
    )
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "running": running}


def read_job_steps(request: dict, runtime: Runtime) -> dict:
    job_id = _name_actions_job(request["link"])
    if job_id is None:
        return {"schema_version": DOCUMENT_SCHEMA_VERSION, "steps": None}
    job = json.loads(_ask_gh(request, runtime, ("api", f"{JOBS_PATH}/{job_id}")))
    return {
        "schema_version": DOCUMENT_SCHEMA_VERSION,
        "steps": [{"name": step["name"], "conclusion": step["conclusion"]} for step in job["steps"]],
    }


def edit_pull_request(request: dict, runtime: Runtime) -> dict:
    _ask_gh(request, runtime, ("pr", "edit", str(request["number"]), "--title", request["title"]))
    return {"schema_version": DOCUMENT_SCHEMA_VERSION}


def read_repository_visibility(request: dict, runtime: Runtime) -> dict:
    record = runtime.run_process(
        ProcessRequest(
            argv=("gh", "repo", "view", "--json", "visibility", "--jq", ".visibility"),
            cwd=request["repository"],
            timeout_s=PUBLICATION_TIMEOUT_S,
            acceptable_exit_codes=EVERY_EXIT_CODE,
            environment=request["environment"],
        )
    )
    public = record.exit_code == 0 and record.stdout.strip() == PUBLIC_VISIBILITY
    return {"schema_version": DOCUMENT_SCHEMA_VERSION, "public": public}
