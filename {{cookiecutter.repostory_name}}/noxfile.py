from __future__ import annotations

import functools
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
APP_ROOT = ROOT / "app" / "src"
SHELLCHECK_IMAGE = "koalaman/shellcheck:v0.9.0"
SHELLCHECK_DIGESTS = {
    "amd64": "sha256:a527e2077f11f28c1c1ad1dc784b5bc966baeb3e34ef304a0ffa72699b01ad9c",
    "arm64": "sha256:beab2609164b01e8f90993c257fd2da5e09dfba23aa58f1acb1a3d2619909a46",
}
SHELLCHECK_ARCH_ALIASES = {
    "amd64": "amd64",
    "x86_64": "amd64",
    "arm64": "arm64",
    "aarch64": "arm64",
}

nox.options.default_venv_backend = "uv"
nox.options.stop_on_first_error = True
nox.options.reuse_existing_virtualenvs = not CI


def install(session: nox.Session, *args):
    groups = []
    for arg in args:
        groups.extend(["--group", arg])

    uv_env = getattr(session.virtualenv, "location", os.getenv("VIRTUAL_ENV"))
    session.run_install(
        "uv",
        "sync",
        "--locked",
        *groups,
        env={"UV_PROJECT_ENVIRONMENT": uv_env},
    )


@functools.lru_cache
def _list_files() -> list[Path]:
    file_list = []
    for cmd in (
        ["git", "ls-files"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ):
        cmd_result = subprocess.run(cmd, check=True, text=True, capture_output=True)
        file_list.extend(cmd_result.stdout.splitlines())
    file_paths = [Path(p) for p in file_list]
    return file_paths


def list_files(suffix: str | None = None) -> list[Path]:
    """List all non-files not-ignored by git."""
    file_paths = _list_files()
    if suffix is not None:
        file_paths = [p for p in file_paths if p.suffix == suffix]
    return file_paths


def shellcheck_platform_image(machine: str | None = None) -> tuple[str, str]:
    detected_machine = (machine or platform.machine()).lower()
    arch = SHELLCHECK_ARCH_ALIASES.get(detected_machine)
    if arch is None:
        supported = ", ".join(sorted(SHELLCHECK_ARCH_ALIASES))
        raise RuntimeError(f"Unsupported shellcheck platform {detected_machine!r}; supported machines: {supported}")

    digest = SHELLCHECK_DIGESTS[arch]
    return f"linux/{arch}", f"{SHELLCHECK_IMAGE}@{digest}"


def run_shellcheck(session, mode="check"):
    shellcheck_platform, shellcheck_image = shellcheck_platform_image()
    shellcheck_cmd = [
        "docker",
        "run",
        "--platform",
        shellcheck_platform,
        "--rm",
        "-v",
        f"{ROOT.absolute()}:/mnt",
        "-w",
        "/mnt",
        "-q",
        shellcheck_image,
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
    install(session, "lint")
    session.run("ruff", "check", "--fix", ".")
    run_shellcheck(session, mode="fmt")
    session.run("ruff", "format", ".")


@nox.session(python=PYTHON_VERSION)
def lint(session):
    """Run linters in readonly mode."""
    install(session, "lint")
    session.run("ruff", "check", "--diff", "--unsafe-fixes", ".")
    session.run("codespell", ".")
    run_shellcheck(session, mode="check")
    session.run("ruff", "format", "--diff", ".")


@nox.session(python=PYTHON_VERSION)
def type_check(session):
    install(session, "type_check")
    with session.chdir(str(APP_ROOT)):
        session.run("mypy", "--config-file", "mypy.ini", ".", *session.posargs)


def _nginx_check_certificates(session, directory):
    live = directory / "letsencrypt/live/ci.example.test"
    live.mkdir(parents=True)
    cert = live / "fullchain.pem"
    key = live / "privkey.pem"
    session.run(
        "openssl",
        "req",
        "-new",
        "-x509",
        "-newkey",
        "rsa:2048",
        "-noenc",
        "-days",
        "1",
        "-subj",
        "/CN=ci.example.test",
        "-out",
        str(cert),
        "-keyout",
        str(key),
        external=True,
        silent=True,
    )
    (live / "chain.pem").write_bytes(cert.read_bytes())

    dhparams = directory / "letsencrypt/dhparams"
    dhparams.mkdir()
    session.run(
        "openssl",
        "genpkey",
        "-genparam",
        "-algorithm",
        "DH",
        "-pkeyopt",
        "group:ffdhe2048",
        "-out",
        str(dhparams / "dhparam.pem"),
        external=True,
    )

    monitoring = directory / "monitoring_certs"
    monitoring.mkdir()
    for name in ("cert.crt", "ca.crt", "monitoring.crt", "monitoring-ca.crt"):
        (monitoring / name).write_bytes(cert.read_bytes())
    for name in ("cert.key", "monitoring.key"):
        (monitoring / name).write_bytes(key.read_bytes())


@nox.session(python=False, default=False)
def check_production(session):
    """Build the production app image and validate the nginx configurations."""
    import yaml

    image = "{{cookiecutter.django_project_name}}-check-production"
    session.run(
        "docker",
        "build",
        "--pull",
        "--progress=plain",
        "--tag",
        image,
        "-f",
        "app/envs/prod/Dockerfile",
        ".",
        external=True,
    )
    try:
        # the static files entrypoint.sh publishes to nginx must be in the final image
        session.run(
            "docker",
            "run",
            "--rm",
            "--entrypoint=test",
            image,
            "-f",
            "/root/static/admin/css/base.css",
            external=True,
        )
    finally:
        session.run("docker", "rmi", image, external=True)

    direct = yaml.safe_load((ROOT / "envs/prod/docker-compose.yml").read_text())
    configurations = [(ROOT / "nginx", direct["services"]["nginx"]["image"])]
    {% if cookiecutter.deployment_type == 'aws' %}
    aws_files = ROOT / "devops/tf/main/files"
    aws_compose = (aws_files / "docker-compose.yml").read_text()
    aws = yaml.safe_load(aws_compose.replace("$${", "${").replace("###", ""))
    configurations.append((aws_files / "nginx", aws["services"]["nginx"]["image"]))
    {% endif %}

    with tempfile.TemporaryDirectory(prefix="nginx-check-") as tmpdir:
        fixtures = Path(tmpdir)
        _nginx_check_certificates(session, fixtures)
        for nginx, image in configurations:
            session.log(f"Checking nginx configuration in {nginx}")
            nginx = nginx.resolve()
            if not (nginx / "templates/default.conf.template").is_file():
                session.error(f"Missing nginx template in {nginx / 'templates'}")
            session.run(
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--add-host=alloy:127.0.0.1",
                "--add-host=host.docker.internal:127.0.0.1",
                "--env=NGINX_HOST=ci.example.test",
                "--env=NGINX_ALB_VPC_CIDR=192.0.2.0/24",
                "--env=OTEL_SERVICE_NAME=nginx",
                "--env=OTEL_SERVICE_NAMESPACE=ci",
                "--env=OTEL_SERVICE_INSTANCE_ID=ci",
                "--env=OTEL_SERVICE_VERSION=ci",
                "--env=OTEL_DEPLOYMENT_ENVIRONMENT=ci",
                f"--mount=type=bind,src={nginx / 'templates'},dst=/etc/nginx/templates,readonly",
                f"--mount=type=bind,src={nginx / 'config_helpers'},dst=/etc/nginx/config_helpers,readonly",
                f"--mount=type=bind,src={fixtures / 'letsencrypt'},dst=/etc/letsencrypt,readonly",
                f"--mount=type=bind,src={fixtures / 'monitoring_certs'},dst=/etc/monitoring_certs,readonly",
                image,
                "nginx",
                "-t",
                external=True,
            )


@nox.session(python=PYTHON_VERSION)
def test(session):
    install(session, "test")
    with session.chdir(str(APP_ROOT)):
        session.run(
            "pytest",
            "-W",
            "ignore::DeprecationWarning",
            "-s",
            "-x",
            "-vv",
            "-n",
            "auto",
            "--cov={{cookiecutter.django_project_name}}",
            "--cov-config=../../pyproject.toml",
            "--cov-report=term-missing",
            "--cov-report=xml",
            "{{cookiecutter.django_project_name}}",
            *session.posargs,
        )
