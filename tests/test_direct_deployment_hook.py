"""Exercise direct deployment through real Git pushes to a temporary server repository."""

import fcntl
import os
import signal
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "{{cookiecutter.repostory_name}}"
HOOK = PROJECT / "bin" / "{% if cookiecutter.deployment_type == 'direct' %}deploy-update-hook.sh{% endif %}"
DEPLOY = PROJECT / "{% if cookiecutter.deployment_type == 'direct' %}deploy.sh{% endif %}"
GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}

RECORDING_DEPLOY = (
    '#!/bin/sh\nset -eu\n[ ! -f "$GIT_DIR/blocked" ]\n'
    'git rev-parse HEAD >> "$GIT_DIR/deployments"\necho "Deployment finished."\n'
)

# Stands in for ssh: the server side runs in its own session, connected to the client only through
# pipes, as under sshd. Interrupting the client therefore leaves the server side running but
# closes its connection, including the stderr that ssh forwards.
FAKE_SSH = """#!/bin/sh
for command; do :; done
fifo="$(dirname "$0")/ssh-stderr.$$"
mkfifo "$fifo"
cat "$fifo" >&2 &
exec setsid sh -c "$command" 2>"$fifo"
"""


def wait_for(condition, timeout=30):
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("condition not met in time")
        time.sleep(0.05)


@contextmanager
def deployment_lock(worktree):
    """Hold the lock a running deployment holds."""
    fd = os.open(worktree, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def lock_is_free(worktree):
    fd = os.open(worktree, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    else:
        return True
    finally:
        os.close(fd)


class Deployment:
    """A local repository and a server bare repository with the template's update hook."""

    def __init__(self, base, branch="master", deploy_script=RECORDING_DEPLOY):
        self.base = base
        self.local = base / "local"
        self.server = base / "server.git"
        self.worktree = base / "application"
        self.deployments = self.server / "deployments"
        self.local.mkdir()
        self.worktree.mkdir()

        self.git("init", "--bare", "--initial-branch=master", str(self.server))
        self.git("init", f"--initial-branch={branch}")
        self.git("config", "user.name", "Deployment test")
        self.git("config", "user.email", "deployment@example.invalid")
        deploy = self.local / "deploy.sh"
        deploy.write_text(deploy_script)
        deploy.chmod(0o755)
        self.initial = self.commit("initial")
        self.git("remote", "add", "production", str(self.server))
        self.git("push", "production", "HEAD:master")

    def git(self, *args, cwd=None, check=True, env=None):
        return subprocess.run(
            ["git", *args],
            cwd=cwd or self.local,
            text=True,
            capture_output=True,
            check=check,
            env={**GIT_ENV, **(env or {})},
            timeout=60,
        )

    def commit(self, version):
        (self.local / "version.txt").write_text(version)
        self.git("add", ".")
        self.git("commit", "-m", version)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def install_hook(self):
        # Install the actual template hook with only its server paths rendered for this fixture.
        hook = self.server / "hooks/update"
        hook.write_text(
            HOOK.read_text()
            .replace("/root/repos/{{ cookiecutter.repostory_name }}.git", str(self.server))
            .replace("/root/domains/{{ cookiecutter.repostory_name }}", str(self.worktree))
        )
        hook.chmod(0o755)
        return hook

    def master(self):
        return self.git("rev-parse", "refs/heads/master", cwd=self.server).stdout.strip()

    def deployed(self):
        return self.deployments.read_text().splitlines() if self.deployments.exists() else []

    def version(self):
        return (self.worktree / "version.txt").read_text()


class DirectDeploymentHookTests(unittest.TestCase):
    def test_failed_deployment_rejects_push_and_allows_retry(self):
        for branch in ("main", "master"):
            with self.subTest(local_branch=branch), tempfile.TemporaryDirectory() as directory:
                self.check_workflow(Path(directory), branch)

    def check_workflow(self, base, branch):
        d = Deployment(base, branch)
        git = d.git
        self.assertEqual(list(d.worktree.iterdir()), [])
        d.install_hook()

        updated = d.commit("updated")
        pushed = git("push", "production", "HEAD:master")
        self.assertIn("Deployment finished.", pushed.stderr)
        self.assertEqual(d.master(), updated)
        self.assertEqual(d.version(), "updated")
        self.assertEqual(d.deployed(), [updated])

        # Other refs, including a tag named master, must not deploy.
        git("push", "production", "HEAD:feature", "HEAD:refs/tags/master")
        self.assertEqual(d.deployed(), [updated])
        git("push", "production", ":refs/tags/master")
        git("push", "production", "HEAD:master")
        self.assertEqual(d.deployed(), [updated])
        deleted = git("push", "production", ":master", check=False)
        self.assertNotEqual(deleted.returncode, 0)
        self.assertEqual(d.master(), updated)
        self.assertEqual(d.deployed(), [updated])

        incoming = d.commit("blocked version")
        blocker = d.server / "blocked"
        blocker.touch()
        failed = git("push", "production", "HEAD:master", check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("hook declined", failed.stderr)
        self.assertEqual((d.server / "deploy.log.1").read_text(), "Deployment finished.\n")
        self.assertEqual(d.master(), updated)
        self.assertEqual(git("rev-parse", "HEAD", cwd=d.server).stdout.strip(), incoming)
        self.assertEqual(d.version(), "blocked version")
        self.assertEqual(d.deployed(), [updated])

        blocker.unlink()
        git("push", "production", "HEAD:master")
        self.assertEqual(d.master(), incoming)
        self.assertEqual(d.deployed(), [updated, incoming])

        git("fetch", "production")
        git("branch", "older-version", d.initial)
        git("push", "--force-with-lease", "production", "older-version:master")
        self.assertEqual(d.master(), d.initial)
        self.assertEqual(d.deployed(), [updated, incoming, d.initial])

    def test_push_is_refused_while_another_deployment_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Deployment(Path(directory))
            d.install_hook()
            first = d.commit("first")
            d.git("push", "production", "HEAD:master")

            second = d.commit("second")
            with deployment_lock(d.worktree):
                refused = d.git("push", "production", "HEAD:master", check=False)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("Another deployment is running on the server.", refused.stderr)
            # Refused before the checkout: the running deployment keeps its files.
            self.assertEqual(d.version(), "first")
            self.assertEqual(d.master(), first)
            self.assertEqual(d.deployed(), [first])

            d.git("push", "production", "HEAD:master")
            self.assertEqual(d.master(), second)
            self.assertEqual(d.deployed(), [first, second])

    def test_hook_refuses_when_master_moved_since_push_started(self):
        with tempfile.TemporaryDirectory() as directory:
            d = Deployment(Path(directory))
            hook = d.install_hook()
            first = d.commit("first")
            d.git("push", "production", "HEAD:master")
            second = d.commit("second")
            d.git("push", "production", f"{second}:refs/heads/staging")

            # A push that started before "first" was accepted still expects the initial commit.
            result = subprocess.run(
                [str(hook), "refs/heads/master", d.initial, second],
                cwd=d.server,
                text=True,
                capture_output=True,
                env={**GIT_ENV, "GIT_DIR": str(d.server)},
                timeout=60,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("master on the server changed while this push was received", result.stderr)
            self.assertEqual(d.version(), "first")
            self.assertEqual(d.master(), first)
            self.assertEqual(d.deployed(), [first])
            self.assertTrue(lock_is_free(d.worktree))

    def test_interrupted_push_finishes_deployment(self):
        # The deployment waits for "release", so the client can be interrupted while it runs.
        # After that it writes more than a pipe holds (64 KiB), so writing to the closed push
        # connection could not succeed by filling a buffer nobody reads.
        deploy_script = (
            "#!/bin/sh\nset -eu\n"
            'touch "$GIT_DIR/started"\n'
            'i=0; while [ ! -f "$GIT_DIR/release" ]; do i=$((i + 1)); [ "$i" -lt 600 ]; sleep 0.05; done\n'
            "pad=$(printf %080d 0)\n"
            'i=0; while [ "$i" -lt 3000 ]; do i=$((i + 1)); echo "output after the client left $i $pad"; done\n'
            'git rev-parse HEAD >> "$GIT_DIR/deployments"\n'
        )
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            d = Deployment(base, deploy_script=deploy_script)
            d.install_hook()
            fake_ssh = base / "fake-ssh"
            fake_ssh.write_text(FAKE_SSH)
            fake_ssh.chmod(0o755)
            ssh_env = {**GIT_ENV, "GIT_SSH_COMMAND": str(fake_ssh), "GIT_SSH_VARIANT": "simple"}
            remote = f"fake-host:{d.server}"

            incoming = d.commit("incoming")
            client = subprocess.Popen(
                ["git", "push", remote, "HEAD:master"],
                cwd=d.local,
                env=ssh_env,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            wait_for((d.server / "started").exists)
            os.killpg(client.pid, signal.SIGINT)  # Ctrl-C in the terminal running git push
            self.assertNotEqual(client.wait(timeout=30), 0)

            retry = d.git("push", remote, "HEAD:master", check=False, env=ssh_env)
            self.assertNotEqual(retry.returncode, 0)
            self.assertIn("Another deployment is running on the server.", retry.stderr)

            (d.server / "release").touch()
            wait_for(lambda: lock_is_free(d.worktree))
            self.assertEqual(d.deployed(), [incoming])
            self.assertIn("output after the client left 3000 ", (d.server / "deploy.log").read_text())

    def test_unread_push_output_does_not_hold_deployment_lock(self):
        deploy_script = RECORDING_DEPLOY + "printf '%010000d\\n' 0\n"
        with tempfile.TemporaryDirectory() as directory:
            d = Deployment(Path(directory), deploy_script=deploy_script)
            hook = d.install_hook()
            incoming = d.commit("incoming")
            d.git("push", "production", "HEAD:refs/heads/staging")

            # Keep the pipe open without reading it, like receive-pack after its log reader stops.
            with subprocess.Popen(
                [str(hook), "refs/heads/master", d.initial, incoming],
                cwd=d.server,
                env=GIT_ENV,
                stderr=subprocess.PIPE,
                pipesize=4096,
                start_new_session=True,
            ) as process:
                try:
                    self.assertEqual(process.wait(timeout=10), 0)
                    self.assertTrue(lock_is_free(d.worktree))
                finally:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGTERM)

            self.assertEqual(d.deployed(), [incoming])
            self.assertEqual((d.server / "deploy.log").read_text().splitlines()[-1], "0" * 10_000)

    def test_manual_deploy_respects_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            worktree = Path(directory)

            # deploy.sh is a template; it stops at the lock check, before any template syntax.
            def deploy():
                return subprocess.run(["sh", str(DEPLOY)], cwd=worktree, text=True, capture_output=True, timeout=60)

            with deployment_lock(worktree):
                refused = deploy()
            self.assertEqual(refused.returncode, 1)
            self.assertIn("Another deployment is running.", refused.stderr)

            # Without another deployment it takes the lock and goes on to its first check.
            unlocked = deploy()
            self.assertEqual(unlocked.returncode, 1)
            self.assertNotIn("Another deployment is running.", unlocked.stderr)
            self.assertIn("Please setup the environment first!", unlocked.stdout)


if __name__ == "__main__":
    unittest.main()
