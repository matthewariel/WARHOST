"""PID 1 of the container: puts the parts together and hands every event to the main thread.

    engine.py    when the game server starts and stops          desk.py    what the page asks for
    page.py      the page as a child                            control.py the socket between the two

Other threads (Steam, the socket, the server's output) only put something into `events` and wake the main thread.
"""
import os
import queue
import secrets
from typing import NamedTuple

from warhost import advice, catalog, folder, form as unraid, ini, lobby, mods, page, ports, programs, settings, sign_in, status, version, work
from warhost.clock import Clock
from warhost.control import Control, refusal
from warhost.desk import Desk
from warhost.engine import AFTER_DOCKER_STOP, Engine
from warhost.game import Game
from warhost.log import Refused, complain, place_of, say
from warhost.memory import Memory
from warhost.signals import Signals
from warhost.steam import Steam
from warhost.updates import EMPTY_FOR, EVERY, Updates

RUN = "/run/warhost"
# Files of v1.22 that nothing reads any more. This WARHOST never writes them.
LEFT_OVER = (".warhost-status", ".warhost-supervisor.pid", ".warhost-upstream.pid", ".warhost-webui.pid", ".warhost-webui.ready", ".warhost-webui.log")


def given_environment():
    """The container's variables as they came in. Python has changed LC_CTYPE in its own copy, and Eugen's server must not see that."""
    with open("/proc/self/environ", "rb") as file:
        entries = [os.fsdecode(entry).partition("=") for entry in file.read().split(b"\0") if entry]
    return {name: value for name, sign, value in entries if sign}


def seconds(text, default):
    """The test seams WARHOST_STATUS_POLL, WARHOST_STATUS_HEARTBEAT, WARHOST_MOD_CHECK and WARHOST_EMPTY_FOR. One that makes no sense must not stop the server."""
    return int(text) if unraid.is_number(text) and int(text) >= 1 else default


def run_folder(environment):
    """A folder of our own outside the settings, for the socket and the status file. None when the container has nowhere to write.

    WARHOST_RUN_DIR is a test seam, not a form field.
    """
    path = environment.get("WARHOST_RUN_DIR") or RUN
    try:
        os.makedirs(path, exist_ok=True)
        # The image leaves it open to everybody, for a container that an owner runs as another user.
        if os.stat(path).st_uid == os.geteuid():
            os.chmod(path, 0o755)
        probe = f"{path}/.probe"
        folder.remove_file(probe)
        folder.write_new(probe, "")
        folder.remove_file(probe)
    except OSError:
        return None
    return path


class Running(NamedTuple):
    """The settings the game server was started with."""
    lobby: dict
    versions: dict
    counts_ai: bool


class Parts:
    """The files, ports and Steam behind the engine. See Engine for when each is used."""

    def __init__(self, form, arguments, environment, clock, memory, lists, place, events):
        self.form, self.arguments, self.environment, self.clock = form, arguments, environment, clock
        self.memory, self.catalog, self.place, self.put = memory, lists, place, events
        self.heartbeat = seconds(environment.get("WARHOST_STATUS_HEARTBEAT", ""), 300)
        # Without this WARHOST does not write the numbers, so there is nothing to restart for.
        self.follows_mods = form.write_config
        self.url, self.pins, self.published = "", {}, None

    def where(self):
        return f": {self.url}" if self.url else ""

    def mod_name(self, mod):
        name = self.catalog.name(mod) or self.memory.mods.get(mod, {}).get("title", "")
        return f"{name} ({mod})" if name else f"Workshop item {mod}"

    def port_taken(self):
        return ports.taken(self.form.port, self.form.port_table)

    def port_problem(self):
        return Refused(advice.port_in_use(self.form), "port", over=lambda: not self.port_taken())

    def steam(self, called_off):
        return Steam(self.form.settings, self.environment, called_off)

    def job(self, function, kind):
        """Runs beside the main thread, and comes back to it as an event."""
        return work.Job(function, lambda job: self.put(kind, job))

    def prepare(self, has_page):
        self.pins = self.memory.pins()
        about = {mod: dict(found) for mod, found in self.memory.mods.items()}

        def look(called_off):
            return settings.prepare(self.form, mods.Lookup(self.form.settings, self.steam(called_off), self.catalog, about, has_page))
        return self.job(look, "prepared")

    def publish(self, new):
        if self.memory.pins() != self.pins:
            # The owner pinned a mod, or let one follow, while Steam was asked. `new` knows nothing of that.
            raise settings.Changed
        settings.publish(self.form, new)
        self.published = self._variables()
        for mod, found in new.found.items():
            about = self.memory.about(mod)
            about.pop("note", None)
            about.pop("pin", None)
            about.update({name: value for name, value in found.items() if value})
            if found.get("version"):
                about["checked"] = int(self.clock.now())
        self.memory.save()
        advice.next_container(self.form, page.port_of(self.form)[0], self.memory.neighbours)

    def is_current(self):
        """Whether variables.ini still is what publish() left. A save in between may have brought a mod without its number."""
        return not self.follows_mods or self._variables() == self.published

    def versions(self, new):
        return dict(mods.split(new.mods))

    def shown_mods(self):
        """Every mod the page has a row for."""
        return [*self.catalog.mods, *(mod for mod, _ in mods.split(ini.read(self._variables())[0].get("ModList", "")))]

    def look_again(self, wanted):
        about = {mod: dict(self.memory.mods.get(mod, {})) for mod in wanted}
        return self.job(lambda called_off: mods.look_again(self.steam(called_off), wanted, about), "checked")

    def arrange(self):
        """The arguments of the next server, and what watches its status file."""
        watched, extra = status.arrange(self.form, self.arguments, self.place)
        reporter = status.Reporter(self.form, watched, self.heartbeat, self.clock, self._variables()) if watched else None
        return [*self.arguments, *extra], reporter

    def _variables(self):
        return folder.read_text(settings.path_of(self.form)) or ""

    def running(self):
        text = self._variables()
        values = ini.read(text)[0]
        decks = folder.read_text(settings.path_of(self.form, settings.DECKS))
        if no_ai := lobby.why_no_ai(text, decks, self.form.web_ui):
            say(f"warning: {no_ai}")
        return Running(lobby.read(text, decks), dict(mods.split(values.get("ModList", ""))), lobby.counts_ai(values, decks))


class Supervisor:
    def __init__(self, form, arguments, environment, signals, home):
        self.signals, self.events = signals, queue.SimpleQueue()
        self.clock, self.leaving, self.reported = Clock(), False, None
        self.lock = folder.lock(form)
        folder.check_writable(form.settings)
        folder.sweep(form.settings)
        lists = catalog.load(f"{home}/webui/scenarios.json")
        self.memory, place = Memory(form.settings), run_folder(environment)
        self.memory.clear_older_release(LEFT_OVER if place else LEFT_OVER[1:])
        self.page = self.arrange_page(form, environment, home, place)

        # What only WARHOST reads stays here. The old lobby fields would reach nobody who wants them.
        for_game = {name: value for name, value in environment.items() if name not in (*unraid.OLD_LOBBY_FIELDS, "WARHOST_WEBUI_KEEP", "WEB_PASSWORD")}
        for_game["EXPOSEDIP"] = form.address
        if "SETTINGS_DIR" in environment:
            for_game["SETTINGS_DIR"] = form.settings
        parts = Parts(form, arguments, environment, self.clock, self.memory, lists, place, self.put)
        parts.url = self.page.url() if self.page else ""
        self.game = Game(form, for_game, self.lock, lambda *said: self.put("said", said))
        self.engine = Engine(self.clock, self.memory, self.game, parts, self.page is not None, seconds(environment.get("WARHOST_STATUS_POLL", ""), 5),
                             Updates(self.clock, self.memory, seconds(environment.get("WARHOST_MOD_CHECK", ""), EVERY),
                                     seconds(environment.get("WARHOST_EMPTY_FOR", ""), EMPTY_FOR), parts.follows_mods))
        self.desk = Desk(form, self.engine, self.memory, self.clock, lists, self.page, version.running(),
                         folder.read_text(f"{os.path.dirname(os.path.abspath(__file__))}/sample_decks.json") or "")

    def arrange_page(self, form, environment, home, place):
        """The page, with its socket open, or None when there will be none."""
        port, problem = page.port_of(form)
        if problem:
            say(problem)
            return None
        if not form.web_ui:
            taken = ports.taken(port, form.port_table)
            say(f"WebUI is off. Port {port} is already in use." if taken else f"WebUI is off. Nothing is listening on port {port}.")
            return None
        program = f"{home}/webui/server.py"
        if not os.path.isfile(program):
            say("warning: The WebUI was not found in this image. Update the container. The game server will still start.")
            return None
        if not place:
            what_to_do = " Remove --user from Extra Parameters, then start the container again." if os.geteuid() else ""
            say(f"warning: WebUI did not start. {RUN} in the container is not writable.{what_to_do} The game server will still start.")
            return None
        socket, account = f"{place}/control.sock", page.user()
        try:
            self.control = Control(socket, account and account.pw_gid, {os.geteuid(), account.pw_uid if account else os.geteuid()},
                                   lambda request: self.put("asked", request))
        except OSError as problem:
            say(f"warning: WebUI did not start. Its way to the game server could not be opened ({problem}). The game server will still start.")
            return None
        return page.Page(form, port, self.clock, environment, program, socket, version.running(), self.sign_in_values(form))

    @staticmethod
    def sign_in_values(form):
        if not form.password:
            return None
        key = form.key
        if not key:
            # With Write Config From Form off the key is only in the owner's own file.
            key = ini.read(folder.read_text(f"{form.settings}/login.ini") or "")[0].get("dedicated_key", "")
        return sign_in.derive(form.password, key or secrets.token_hex(32))

    def put(self, kind, what):
        """From any thread."""
        self.events.put((kind, what))
        self.signals.wake()

    def run(self):
        """Until the container has to end. Returns its exit code."""
        engine = self.engine
        if self.page:
            self.page.tick()
        engine.boot()
        while engine.exit_code is None:
            try:
                self.turn()
            except Exception as problem:
                # A disk with a bad moment, or a mistake in here, must not end a match that is being played.
                if self.leaving:
                    raise
                self.report(problem)
                self.signals.sleep(1)
        if self.page:
            self.page.end()
        work.let_end(1)
        return engine.exit_code

    def turn(self):
        engine = self.engine
        if self.signals.stop and not self.leaving:
            self.leaving = True
            engine.shut_down()
        self.take_events()
        engine.tick()
        if self.page and not self.leaving:
            self.page.tick()
        programs.collect_orphans()
        if engine.exit_code is None and self.events.empty():
            self.signals.sleep(min(engine.wait(), self.page.wait() if self.page and not self.leaving else 3600))

    def report(self, problem):
        """At most one line a minute, because what fails once may fail every second."""
        now = self.clock.steady()
        if self.reported is None or now - self.reported >= 60:
            self.reported = now
            complain(f"warning: WARHOST had a problem of its own and goes on: {type(problem).__name__}: {problem} ({place_of(problem)}).")

    def take_events(self):
        while not self.events.empty():
            kind, what = self.events.get()
            if kind == "asked" and self.leaving:
                what.answer(refusal("The container is being stopped.", "called_off"))
            elif kind == "asked":
                self.desk.handle(what)
            elif kind == "said":
                self.engine.server_said(*what)
            else:
                getattr(self.engine, kind)(what)


def main(starter, arguments):
    # First of all, so that no signal is lost on PID 1 while a start takes its time.
    signals = Signals()
    os.umask(0o022)
    environment = given_environment()
    say(f"This is WARHOST {version.running()}.")
    try:
        form = unraid.read(environment)
        if signals.stop:
            return AFTER_DOCKER_STOP
        return Supervisor(form, arguments, environment, signals, os.path.dirname(os.path.abspath(starter))).run()
    except Refused as problem:
        complain(str(problem))
        return 1
    except OSError as problem:
        complain(f"The container stops because of an unexpected error: {problem}. Check the settings folder, then start it again.")
        return 1
