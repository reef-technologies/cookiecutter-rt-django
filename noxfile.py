"""
nox configuration for cookiecutter project template.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

import nox

CI = os.environ.get("CI") is not None

ROOT = Path(".")
PYPROJECT = nox.project.load_toml("pyproject.toml")
PYTHON_VERSION = PYPROJECT["project"]["requires-python"].strip("=~.*")

# tested default config overrides
CRUFT_TESTED_CONFIG_MATRIX = {
    "default": {},
    "observability_off": {"observability": False},
}
CRUFT_TESTED_CONFIGS = os.getenv("CRUFT_TESTED_CONFIGS", ",".join(CRUFT_TESTED_CONFIG_MATRIX)).split(",")

nox.options.default_venv_backend = "uv"
nox.options.reuse_existing_virtualenvs = True

MD_PATHS = ["*.md"]


def get_cruft_config(config_name="default", **kw):
    with (Path(__file__).parent / "cookiecutter.json").open() as f:
        cruft_config = json.load(f)
    overrides = CRUFT_TESTED_CONFIG_MATRIX[config_name]
    complete_config = {**cruft_config, **overrides, **kw}
    config_hash = hashlib.sha256(json.dumps(complete_config, sort_keys=True).encode()).hexdigest()
    complete_config["django_project_name"] = f"{config_name}_{config_hash[:8]}"
    complete_config["repostory_name"] = complete_config["django_project_name"].replace("_", "-")
    return complete_config


@contextlib.contextmanager
def with_dirty_commit(session):
    """
    Returned context manager will commit changes to the git repository if it is dirty.

    This is needed because tools like `cruft` only use committed changes.
    """
    is_dirty = not CI and subprocess.run(["git", "diff", "--quiet"], check=False).returncode
    if is_dirty:
        with tempfile.TemporaryDirectory(prefix="rt_tmpl_repo") as tmpdir:
            session.log(f"Found dirty git repository, temporarily committing changes in {tmpdir}")
            subprocess.run(["cp", "-r", ".", tmpdir], check=True)
            with session.chdir(tmpdir):
                subprocess.run(["git", "add", "-A"], check=True)
                subprocess.run(["git", "commit", "-m", "nox: dirty commit"], check=True)
                yield
    else:
        yield


@functools.lru_cache
def _list_files() -> list[Path]:
    file_list = []
    for cmd in (
        ["git", "ls-files"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ):
        cmd_result = subprocess.run(cmd, check=True, text=True, capture_output=True)
        file_list.extend(cmd_result.stdout.splitlines())
    return [Path(p) for p in file_list]


def list_files(suffix: str | None = None) -> list[Path]:
    """List all non-files not-ignored by git."""
    file_paths = _list_files()
    if suffix is not None:
        file_paths = [p for p in file_paths if p.suffix == suffix]
    return file_paths


def run_readable(session, mode="check"):
    arch = platform.machine().lower()
    if arch in {"arm64", "aarch64"}:
        session.log("Skipping readable on ARM architecture")
        return

    session.run(
        "docker",
        "run",
        "--rm",
        "-v",
        f"{ROOT.absolute()}:/data",
        "-w",
        "/data",
        "ghcr.io/bobheadxi/readable:v0.5.0@sha256:423c133e7e9ca0ac20b0ab298bd5dbfa3df09b515b34cbfbbe8944310cc8d9c9",
        mode,
        *MD_PATHS,
        external=True,
    )


def run_shellcheck(session, mode="check"):
    arch = platform.machine().lower()
    if arch in {"arm64", "aarch64"}:
        image = "koalaman/shellcheck:0.9.0@sha256:f35e8987b02760d4e76fc99a68ad5c42cc10bb32f3dd2143a3cf92f1e5446a45"
    else:
        image = "koalaman/shellcheck:0.9.0@sha256:a527e2077f11f28c1c1ad1dc784b5bc966baeb3e34ef304a0ffa72699b01ad9c"

    shellcheck_cmd = [
        "docker",
        "run",
        "--rm",
        "-v",
        f"{ROOT.absolute()}:/mnt",
        "-w",
        "/mnt",
        "-q",
        image,
    ]

    files = list_files(suffix=".sh")
    if not files:
        session.log("No shell files found")
        return
    shellcheck_cmd.extend(files)

    if mode == "fmt":
        with tempfile.NamedTemporaryFile(mode="w+") as diff_file:
            session.run(
                *shellcheck_cmd,
                "--format=diff",
                external=True,
                stdout=diff_file,
                success_codes=[0, 1],
            )
            diff_file.seek(0)
            diff = diff_file.read()
            if len(diff.splitlines()) > 1:  # ignore single-line message
                session.log("Applying shellcheck patch:\n%s", diff)
                subprocess.run(
                    ["patch", "-p1"],
                    input=diff,
                    text=True,
                    check=True,
                )

    session.run(*shellcheck_cmd, external=True)


@nox.session(name="format", python=PYTHON_VERSION)
def format_(session):
    """Lint the code and apply fixes in-place whenever possible."""
    uv_env = getattr(session.virtualenv, "location", os.getenv("VIRTUAL_ENV"))
    session.run_install(
        "uv",
        "sync",
        "--locked",
        "--extra",
        "format",
        env={"UV_PROJECT_ENVIRONMENT": uv_env},
    )

    session.run("ruff", "check", "--fix", ".")
    run_shellcheck(session, mode="fmt")
    run_readable(session, mode="fmt")
    session.run("ruff", "format", ".")


@nox.session(python=PYTHON_VERSION)
def lint(session):
    """Run linters in readonly mode."""
    uv_env = getattr(session.virtualenv, "location", os.getenv("VIRTUAL_ENV"))
    session.run_install(
        "uv",
        "sync",
        "--locked",
        "--extra",
        "lint",
        env={"UV_PROJECT_ENVIRONMENT": uv_env},
    )

    session.run("ruff", "check", "--diff", "--unsafe-fixes", ".")
    session.run("codespell", ".")
    run_shellcheck(session, mode="check")
    run_readable(session, mode="check")
    session.run("ruff", "format", "--diff", ".")


@contextlib.contextmanager
def crufted_project(session, cruft_config):
    uv_env = getattr(session.virtualenv, "location", os.getenv("VIRTUAL_ENV"))
    session.run_install(
        "uv",
        "sync",
        "--locked",
        "--extra",
        "format",  # ruff is needed for the formatter hook
        env={"UV_PROJECT_ENVIRONMENT": uv_env},
    )

    tmpdir = crufted_project.tmpdir
    if not tmpdir:
        session.notify("cleanup_crufted_project")
        crufted_project.tmpdir = tmpdir = tempfile.TemporaryDirectory(prefix="rt_crufted_")
    tmpdir_path = Path(tmpdir.name)
    tmpdir_path.mkdir(exist_ok=True)

    project_path = tmpdir_path / cruft_config["repostory_name"]
    if not project_path.exists():
        session.log("Creating project in %s", tmpdir.name)
        with with_dirty_commit(session):
            session.run(
                "cruft",
                "create",
                ".",
                "--output-dir",
                str(tmpdir_path),
                "--no-input",
                "--extra-context",
                json.dumps(cruft_config),
            )
        with session.chdir(project_path):
            session.run("git", "init", external=True)
            session.run("./setup-dev.sh", external=True)

    with session.chdir(project_path):
        yield project_path


crufted_project.tmpdir = None


def rm_root_owned(session, dirpath):
    assert not ROOT.is_relative_to(dirpath)  # sanity check before we nuke dirpath
    children = sorted(dirpath.iterdir())
    session.run(
        "docker",
        "run",
        "--rm",
        "-v",
        f"{dirpath}:/tmpdir/",
        "alpine:3.24",
        "rm",
        "-rf",
        *[f"/tmpdir/{f.name}" for f in children],
        external=True,
    )


@contextlib.contextmanager
def docker_up(session):
    session.run("docker", "compose", "up", "-d")
    try:
        yield
    finally:
        session.run("docker", "compose", "down", "-v", "--remove-orphans")


@nox.session(python=PYTHON_VERSION, tags=["crufted_project"])
@nox.parametrize("cruft_config_name", CRUFT_TESTED_CONFIGS)
def lint_crufted_project(session, cruft_config_name):
    cruft_config = get_cruft_config(cruft_config_name)
    with crufted_project(session, cruft_config):
        session.run("nox", "-s", "lint")  # TODO: RT-49 re-enable 'type_check'


@nox.session(python=PYTHON_VERSION, tags=["crufted_project"])
@nox.parametrize("cruft_config_name", CRUFT_TESTED_CONFIGS)
def test_crufted_project(session, cruft_config_name):
    cruft_config = get_cruft_config(cruft_config_name)
    with crufted_project(session, cruft_config):
        with docker_up(session):
            session.run("nox", "-s", "test")


@nox.session(python=PYTHON_VERSION, tags=["crufted_project"])
@nox.parametrize(
    "overrides",
    [
        nox.param({"deployment_type": "aws"}, id="aws"),
        nox.param(
            {
                "deployment_type": "direct",
                "monitoring": False,
                "observability": False,
                "use_celery": False,
                "use_channels": False,
                "use_flower": False,
            },
            id="minimal_direct",
        ),
    ],
)
def check_crufted_production(session, overrides):
    """Build the production image and check nginx for the rendered template."""
    with crufted_project(session, get_cruft_config(**overrides)):
        session.run("uvx", "--with", "pyyaml", "nox", "-vs", "check_production", external=True)


@nox.session(python=PYTHON_VERSION, tags=["crufted_project"])
@nox.parametrize("cruft_config_name", CRUFT_TESTED_CONFIGS)
def test_node_exporter_compose(session, cruft_config_name):
    """Check that the AWS and direct deployments configure node-exporter the same way."""
    import yaml

    with crufted_project(session, get_cruft_config(cruft_config_name, deployment_type="aws")) as project_path:
        # AWS projects also contain the direct deployment's compose file
        direct = yaml.safe_load((project_path / "envs/prod/docker-compose.yml").read_text())
        # the AWS file is a Terraform template; undo its escaping
        aws_template = (project_path / "devops/tf/main/files/docker-compose.yml").read_text()
        aws = yaml.safe_load(aws_template.replace("$${", "${"))

    direct_service = direct["services"]["node-exporter"]
    aws_service = aws["services"]["node-exporter"]
    if direct_service != aws_service:
        session.error(
            "node-exporter differs between envs/prod/docker-compose.yml and devops/tf/main/files/docker-compose.yml:\n"
            f"direct: {json.dumps(direct_service, indent=2)}\naws: {json.dumps(aws_service, indent=2)}"
        )


@nox.session(python=PYTHON_VERSION, tags=["crufted_project"])
@nox.parametrize("enabled", [True, False], ids=["collector", "no_collector"])
@nox.parametrize("deployment_type", ["direct", "aws"])
def test_rt_security_collector(session, deployment_type, enabled):
    """Check that the deploy installs the host collector, and only when it is asked for."""
    script = "bin/rt-security-collector.sh"
    installers = {
        "direct": ["deploy.sh"],
        "aws": ["devops/tf/main/files/cloud-init.yml", "devops/tf/main/modules/backend/files.tf"],
    }
    config = get_cruft_config(deployment_type=deployment_type, rt_security_collector=enabled)
    with crufted_project(session, config) as project_path:
        texts = {name: (project_path / name).read_text() for name in installers[deployment_type]}
        copy = (project_path / script).read_text() if (project_path / script).exists() else None
        runs = os.access(project_path / script, os.X_OK)

    found = {name: "rt-security-collector.sh" in text for name, text in texts.items()} | {script: copy is not None}
    if set(found.values()) != {enabled}:
        session.error(f"rt_security_collector={enabled}, but the project mentions it in: {found}")
    # Jinja would change the script: it has double curly braces for Docker.
    if enabled and (copy != (ROOT / "{{cookiecutter.repostory_name}}" / script).read_text() or not runs):
        session.error(f"{script} is not an executable copy of the template's file")


@nox.session(python=PYTHON_VERSION, tags=["crufted_project"])
def test_check_template_update(session):
    """Check that the generated `bin/check-template-update.sh` reports how far the project lags the template."""
    template_path = ROOT.absolute()

    def git_output(*args):
        return subprocess.run(["git", *args], cwd=template_path, check=True, text=True, capture_output=True).stdout

    head = git_output("rev-parse", "HEAD").strip()
    base = git_output("rev-parse", "HEAD~20").strip()
    expected_behind = int(
        git_output(
            "rev-list",
            "--count",
            f"{base}..{head}",
            "--",
            "{{cookiecutter.repostory_name}}",
            "hooks",
            "cookiecutter.json",
        )
    )
    assert expected_behind > 0, "pick an older base commit, the last 20 commits do not touch the generated project"

    with crufted_project(session, get_cruft_config()) as project_path:
        cruft_json_path = project_path / ".cruft.json"
        original_cruft_json = cruft_json_path.read_text()

        def check(**cruft_overrides):
            if cruft_overrides:
                cruft_json_path.write_text(json.dumps({**json.loads(original_cruft_json), **cruft_overrides}))
            else:
                cruft_json_path.unlink()
            result = subprocess.run(["bin/check-template-update.sh"], text=True, capture_output=True, check=False)
            session.log("check-template-update.sh with %s -> %r", cruft_overrides, result.stdout)
            assert result.returncode == 0, result
            return result.stdout.strip()

        try:
            assert check(template=str(template_path), commit=head) == ""
            behind = check(template=str(template_path), commit=base)
            assert behind.startswith(f"This project is {expected_behind} commits behind"), behind
            assert check(template=str(template_path), commit="0" * 40) == ""
            assert check(template=str(template_path / "does-not-exist"), commit=base) == ""
            assert check() == ""  # no .cruft.json
        finally:
            cruft_json_path.write_text(original_cruft_json)


@nox.session(python=False, tags=["crufted_project"])
def test_restore_db(session):
    """Check that truncated archives and SQL errors roll back the restore."""
    session.run(
        "docker",
        "run",
        "--rm",
        "--network=none",
        "--user=postgres",
        "-v",
        f"{ROOT.absolute()}:/repo:ro",
        "-w",
        "/repo",
        "postgres:17",
        "bash",
        "tests/test_restore_db.sh",
        external=True,
    )


@nox.session(python=False, tags=["crufted_project"])
def test_direct_deployment_hook(session):
    """Check that failed direct deployments reject Git pushes and can be retried."""
    session.run(
        "python3", "-m", "unittest", "discover", "-s", "tests", "-p", "test_direct_deployment_hook.py", external=True
    )


@nox.session(python=PYTHON_VERSION)
def cleanup_crufted_project(session):
    if crufted_project.tmpdir:
        # workaround for docker compose creating root-owned files
        rm_root_owned(session, Path(crufted_project.tmpdir.name))
        crufted_project.tmpdir.cleanup()
        crufted_project.tmpdir = None
