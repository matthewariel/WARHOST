"""A pretend Unraid: a container with a Docker of its own and the code of Unraid's Docker page. Standard library only.

    with Box("7.3.6", {"ghcr.io/owner/app:latest": "the-image-to-test"}, scope="app-install") as box:
        box.apply("form.xml", {"Game Port": "10410"})      Apply on the form of a new container
        box.edit("app", {"Game Port": "10420"})            Edit and Apply on one that is there
        box.offer({"ghcr.io/owner/app:latest": "newer"})   the registry has a newer image now
        box.update("app")                                  "apply update" on the Docker tab

It has no way to the internet. Images come from this machine and are served inside under the names that the form uses.
There is nothing about one project in this folder. A project keeps its own checks beside it.
"""
import hashlib
import json
import os
import pathlib
import re
import shlex
import subprocess
import time
import urllib.request
import uuid

HERE = pathlib.Path(__file__).resolve().parent
VERSIONS = json.loads((HERE / "versions.json").read_text())
SCRIPTS = "/usr/local/emhttp/plugins/dynamix.docker.manager/scripts"
TEMPLATES = "/boot/config/plugins/dockerMan/templates-user"


class BoxError(Exception):
    """The box itself could not work, so nothing was tested."""


class Refused(Exception):
    """What a user does was refused: Unraid did not take the form, an update ended with an error, or a command of a guide failed."""


OPEN = set()  # the boxes of this process, so that an interrupted run can take them down


def close_all():
    for box in list(OPEN):
        box.close()


def sweep(scope):
    """Removes what a killed run has left behind. The label says which process made a box, and those of living ones stay."""
    for kind, remove in (("ps -a", "rm -f -v"), ("network ls", "network rm")):
        for line in run("docker", *kind.split(), "--filter", f"label=scope={scope}", "--format", '{{.ID}} {{.Label "made-by"}}').splitlines():
            number, _, maker = line.partition(" ")
            if maker.isdigit() and not pathlib.Path(f"/proc/{maker}").exists():
                run("docker", *remove.split(), number, check=False)


def run(*command, stdin=None, check=True, timeout=300):
    done = subprocess.run([str(part) for part in command], input=stdin, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    text = done.stdout.decode(errors="replace")
    if check and done.returncode:
        raise BoxError(f"{' '.join(map(str, command[:4]))} ended with {done.returncode}: {text.strip()[-600:]}")
    return text


def newest():
    """The newest finished version of Unraid. It joins the known ones, with the checksum of what GitHub gives now."""
    tags = run("git", "ls-remote", "--tags", "https://github.com/unraid/webgui")
    version = max(re.findall(r"refs/tags/(\d\.\d+\.\d+)$", tags, re.M), key=lambda tag: [int(part) for part in tag.split(".")])
    if version not in VERSIONS:
        with urllib.request.urlopen(f"https://codeload.github.com/unraid/webgui/tar.gz/refs/tags/{version}", timeout=120) as reply:
            VERSIONS[version] = hashlib.sha256(reply.read()).hexdigest()
    return version


def build(version, scope):
    """The image of the box for one version of Unraid. Docker keeps it, so only the first time takes long and needs the internet."""
    tag = f"{scope}:unraid-{version}"
    run("docker", "build", "-q", "--label", f"scope={scope}", "--build-arg", f"UNRAID={version}", "--build-arg", f"SHA256={VERSIONS[version]}", "-t", tag, HERE, timeout=900)
    return tag


class Box:
    def __init__(self, version, images, scope, memory="3g", cpus="4", mounts=()):
        """`images` is what the registry inside offers: name in the form -> image on this machine. `mounts` are docker's own words for -v."""
        self.version, self.scope, self.name = version, scope, f"{scope}-{uuid.uuid4().hex[:8]}"
        self.labels = ("--label", f"scope={scope}", "--label", f"made-by={os.getpid()}")
        self.images, self.limits, self.mounts = images, ("--memory", memory, "--cpus", cpus), [part for mount in mounts for part in ("-v", mount)]

    def __enter__(self):
        image = build(self.version, self.scope)
        OPEN.add(self)
        run("docker", "network", "create", "--internal", *self.labels, self.name)
        try:
            # Docker in Docker needs the rights. 192.0.2.53 answers nobody, so no name outside is ever looked up.
            run("docker", "run", "-d", "--privileged", "--name", self.name, "--hostname", "Tower", *self.labels, "--network", self.name,
                "--dns", "192.0.2.53", *self.limits, *self.mounts, image)
            self.ip = run("docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", self.name).strip()
            end = time.monotonic() + 90
            while "ready" not in self.sh("docker version >/dev/null 2>&1 && curl -sf http://127.0.0.1/v2/ >/dev/null && echo ready; true"):
                if time.monotonic() > end:
                    raise BoxError("Docker or the registry inside the box did not start:\n" + run("docker", "logs", "--tail", "20", self.name, check=False))
                time.sleep(0.3)
            self.offer(self.images)
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, _, problem, __):
        try:
            # What went wrong is often only in the log of the container inside, and that goes with the box.
            for name in self.sh("docker ps -a --format '{{.Names}}'", check=False, timeout=30).split() if problem else ():
                problem.add_note(f"The log of {name} ends with:\n" + "\n".join(self.log(name).splitlines()[-15:]))
        except Exception as second:  # the first problem is the one to tell
            problem.add_note(f"Its logs could not be read: {second}")
        finally:
            self.close()

    def close(self):
        run("docker", "rm", "-f", "-v", self.name, check=False)
        run("docker", "network", "rm", self.name, check=False)
        OPEN.discard(self)

    def sh(self, script, stdin=None, check=True, timeout=300):
        """Runs a script inside, as root on Unraid's terminal would."""
        return run("docker", "exec", "-i", self.name, "sh", "-c", script, stdin=stdin, check=check, timeout=timeout)

    def types(self, line, folder="/root"):
        """A command that a guide tells people to type."""
        done = self.sh(f"cd {shlex.quote(folder)} && {{ {line}\n}} && echo '#typed'", check=False)
        if not done.endswith("#typed\n"):
            raise Refused(f"{line!r} ended with an error: {done.strip()[-600:]}")
        return done.removesuffix("#typed\n")

    def docker(self, *args, check=True):
        return self.sh("docker " + shlex.join(map(str, args)), check=check)

    def write(self, path, text):
        self.sh(f"mkdir -p {shlex.quote(str(pathlib.PurePosixPath(path).parent))} && cat > {shlex.quote(path)}", stdin=text.encode())

    def read(self, path):
        return self.sh(f"cat {shlex.quote(path)}")

    def offer(self, images):
        """Puts images into the registry inside. The box's Docker does not have them until somebody pulls."""
        for name, image in images.items():
            moved = f"{self.scope}/moved:{uuid.uuid4().hex[:8]}"
            run("docker", "tag", image, moved)
            try:
                sending = subprocess.Popen(["docker", "save", moved], stdout=subprocess.PIPE)
                loading = subprocess.run(["docker", "exec", "-i", self.name, "docker", "load"], stdin=sending.stdout, capture_output=True)
                sending.stdout.close()
                if sending.wait() or loading.returncode:
                    raise BoxError(f"{image} did not get into the box: {loading.stderr.decode()[-300:]}")
            finally:
                run("docker", "rmi", moved, check=False)
            # The name may be in use by a container inside, so it is only borrowed for the push.
            before = self.sh(f"docker image inspect -f '{{{{.Id}}}}' {name} 2>/dev/null; true").strip()
            self.sh(f"docker tag {moved} {name} && docker push -q {name}")
            self.sh(f"docker rmi {name} {moved} >/dev/null 2>&1; true")
            if before:
                self.sh(f"docker tag {before} {name}")

    # What the owner does on Unraid's pages

    def apply(self, form, values=None, existing="", repository=""):
        """Add Container with this template: fills in the values by the names of the fields, and presses Apply. Returns the Docker command."""
        text = pathlib.Path(form).read_text()
        self.write("/pretend/form.xml", text)
        return self._press("/pretend/form.xml", values, existing, repository)

    def edit(self, name, values, repository=""):
        """Edit on a container that is there. Unraid shows its own saved copy of the form, not the newest one of the project."""
        return self._press(f"{TEMPLATES}/my-{name}.xml", values, name, repository)

    def _press(self, template, values, existing, repository):
        asked = {"template": template, "values": values or {}, "existing": existing, "repository": repository}
        self.sh("rm -f /pretend/last-command")
        said = self.sh("php /opt/pretend/apply.php", stdin=json.dumps(asked).encode(), check=False)
        if "The command finished successfully" not in said:
            raise Refused(f"Apply did not work: {said[-800:]}")
        return self.command()

    def command(self):
        """The last "docker create" or "docker run" that Unraid used, as a list of arguments."""
        return self.read("/pretend/last-command").splitlines()

    def update(self, name):
        """ "apply update" and "force update" on the Docker tab. Returns what Unraid's window says."""
        self.sh("rm -f /pretend/messages /pretend/last-command")
        self.sh(f"php {SCRIPTS}/update_container {shlex.quote(name)}", check=False)
        said = self.sh("cat /pretend/messages", check=False)
        if "The command finished successfully" not in said:
            raise Refused(f"the update did not work: {said[-800:]}")
        return said

    def php(self, code):
        """Some of Unraid's own functions, after its Docker page has been loaded."""
        start = '$docroot=$_SERVER["DOCUMENT_ROOT"]="/usr/local/emhttp";chdir($docroot);require_once "$docroot/plugins/dynamix.docker.manager/include/DockerClient.php";'
        return self.sh(f"php -r {shlex.quote(start + code)}")

    def stop(self, name):
        """The Stop button, with the time that Unraid gives. Returns the exit code: 137 means that the container was killed."""
        self.php(f'$d=new DockerClient();$d->stopContainer({json.dumps(name)});')
        running, code = self.docker("inspect", "-f", "{{.State.Running}} {{.State.ExitCode}}", name).split()
        if running != "false":
            raise Refused(f"{name} still runs after Stop")
        return int(code)

    def start(self, name):
        self.php(f'$d=new DockerClient();$d->startContainer({json.dumps(name)});')

    def web_address(self, name):
        """Where the WebUI entry in the container's menu leads."""
        return self.php(f'$t=new DockerTemplates();echo $t->getAllInfo(true)[{json.dumps(name)}]["url"];').strip()

    def log(self, name):
        return self.docker("logs", name, check=False)
