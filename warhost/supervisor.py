"""PID 1 of the container: finds the servers, puts the parts together, and hands every event to the main thread.

    places.py    which servers there are                        server.py  one server with everything of its own
    engine.py    when a game server starts and stops            desk.py    what the page asks of it
    page.py      the page as a child                            control.py the socket between the two

There is one page and one socket for all servers. Other threads (Steam, the socket, a server's output) only put something
into `events` and wake the main thread. Whatever goes wrong for one server is caught here, so that the others play on.
"""
import os
import queue
import secrets
from typing import NamedTuple

from warhost import advice, catalog, desk, folder, form as unraid, ini, page, places, ports, programs, sign_in, tile, version, work
from warhost.clock import Clock
from warhost.control import Control, refusal
from warhost.engine import AFTER_DOCKER_STOP, AGAIN
from warhost.log import Refused, Troubles, as_refused, complain, for_the_page, say
from warhost.public_ip import EVERY, PublicIP
from warhost.server import Server, Shared, seconds
from warhost.signals import Signals

RUN = "/run/warhost"
OWN_FILES = "Write Config From Form is off, so the settings files are yours to bring. Put login.ini, variables.ini and params_for_ai.json into {}, then restart the container."


def given_environment():
    """The container's variables as they came in. Python has changed LC_CTYPE in its own copy, and Eugen's server must not see that."""
    with open("/proc/self/environ", "rb") as file:
        entries = [os.fsdecode(entry).partition("=") for entry in file.read().split(b"\0") if entry]
    return {name: value for name, sign, value in entries if sign}


def run_folder(environment):
    """A folder of our own outside the settings, for the socket and the status files. None when the container has nowhere to write.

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


class Closed(NamedTuple):
    """A server that WARHOST must leave alone for now."""
    problem: str
    code: str
    since: int


class Supervisor:
    def __init__(self, form, arguments, environment, signals, home):
        self.signals, self.events = signals, queue.SimpleQueue()
        self.clock, self.leaving = Clock(), False
        self.report = Troubles(self.clock).report
        run, layout = run_folder(environment), places.look(form.settings, form.port)
        self.form = form = form._replace(many=layout.many)
        if layout.many and not run:
            # A server of several needs a folder in there. A container that was made before 1.30 has only one, and runs on.
            raise Refused(f"WARHOST cannot write to {RUN} in the container. Remove --user from Extra Parameters, then start the container again.")
        # A first game port that two folders claim keeps its place, so that the page says what is wrong with it.
        chosen, self.left_out = places.choose(layout.servers, form.port, places.MOST - (form.port in layout.doubles))
        self.strays, self.mount_problem = layout.strays, ""
        self.servers, self.closed, self.since, self.look_at = {}, {}, int(self.clock.now()), 0
        lists = catalog.load(f"{home}/webui/scenarios.json")
        self.page = self.arrange_page(environment, home, run, [one.settings for one in chosen])
        # WARHOST_ADDRESS_CHECK is a test seam, not a form field.
        self.public = PublicIP(form.address, environment, self.clock, signals.wake, seconds(environment.get("WARHOST_ADDRESS_CHECK", ""), EVERY))
        self.shared = Shared(form, arguments, environment, self.clock, lists, run, self.page, desk.about_all(form, self.page, version.running(), lists),
                             folder.read_text(f"{os.path.dirname(os.path.abspath(__file__))}/sample_decks.json") or "", self.public, self.put)
        if layout.many:
            self.look_around(layout, chosen, arguments)
        for place in chosen:
            self.open(place, chosen)
        for port, folders in sorted(layout.doubles.items(), key=lambda double: (double[0] != form.port, double[0])):
            if len(self.servers) + len(self.closed) < places.MOST:
                self.close(port, self.double(port, folders))
            else:
                say(f"warning: The server on game port {port} is not used. {self.double(port, folders)}")
        if layout.many and not (layout.servers or layout.doubles or layout.strays):
            self.make_example()
        if not self.page and self.closed and not self.servers:
            raise Refused(next(iter(self.closed.values())).problem)

    # The servers

    def look_around(self, layout, chosen, arguments):
        """What the owner should know about a folder for many servers."""
        try:
            places.mark(self.form.settings)
        except Refused as problem:
            if not self.page and not chosen:
                raise
            self.mount_problem = str(problem)
            say(f"warning: {problem}")
        if layout.loose:
            say("note: There are settings of a server right in the Settings Folder, left by an older WARHOST. They are not used. Every server has a folder of its own.")
        for place, why in layout.strays:
            what_to_do = {"name": "its name is not a game port. Rename that folder to the server's game port, such as 10401", "link": "it is a link",
                          "copy": "it says that it is the server on a game port that another folder has already. To use this one as well, delete warhost.json "
                                  "in it, and give it the name of a free game port if it has none",
                          "nested": "it has servers of its own in it. Move their folders up into the Settings Folder, and what is left of it out of there"}[why]
            say(f"warning: There is a server in {place} that is not used, because {what_to_do}.")
        for one in self.left_out:
            say(f"warning: The server on game port {one.port} in {places.shown(one.folder)} is not used, because one Eugen key runs {places.MOST} servers.")
        if len(chosen) > 1 and arguments:
            say("note: The container's arguments go to every server, so a port or a file named there is the same for all of them.")

    @staticmethod
    def double(port, folders):
        return Refused(f"Two folders say that they are the server on game port {port}: {' and '.join(folders)}. Move the one you do not want "
                       "out of the Settings Folder.", "double")

    def open(self, place, others=(), new=False):
        """Takes a server's folder. Returns whether that worked."""
        first = self.first([one.port for one in others] or [place.port]) == place.port
        try:
            places.check(self.form.settings, place)
            self.servers[place.port] = Server(self.shared, place, first, new)
        except Exception as problem:
            if new or not self.page and len(others) == 1:
                # Without a page and without another server there is nothing this container could go on for.
                raise
            self.close(place.port, problem if isinstance(problem, OSError) else as_refused(problem))
            return False
        self.closed.pop(place.port, None)
        return True

    def first(self, game_ports=None):
        """The server that counts as the container's own where there can be only one, also while it cannot run."""
        return min({*self.servers, *self.closed} if game_ports is None else game_ports, key=lambda port: (port != self.form.port, port), default=None)

    def close(self, port, problem):
        """`problem` is why WARHOST must leave this server alone for now."""
        text = for_the_page(problem, "wait a moment") if self.page else str(problem)
        code = problem.code if isinstance(problem, Refused) and problem.code in ("held", "double") else "folder"
        before = self.closed.get(port)
        if not before or before.problem != text:
            complain(f"warning: The server on game port {port} cannot run now. {text} WARHOST looks again every {AGAIN} seconds.")
            self.closed[port] = Closed(text, code, int(self.clock.now()))

    def look_at_closed(self):
        """Another container may have let go of a folder, or the owner has put it in order."""
        self.mark_again()
        layout = places.look(self.form.settings, self.form.port)
        for port in list(self.closed):
            place = next((one for one in layout.servers if one.port == port), None)
            if place and layout.many == self.form.many:
                if self.open(place, [*(server.place for server in self.servers.values()), place]):
                    server = self.servers[port]
                    with server.speaking():
                        say("This server can run again.")
                    self.for_one(server, lambda: server.engine.boot(always=port == self.first()))
            elif port in layout.doubles:
                self.close(port, self.double(port, layout.doubles[port]))
            elif layout.many and self.form.many:
                # Its folder is gone, so the slot is free.
                del self.closed[port]

    def make_example(self):
        """Something to look at after a new install. It never starts by itself, or WARNO's list would fill up with servers nobody plays on."""
        if not self.form.write_config:
            if not self.page:
                raise Refused(OWN_FILES.format(f"{self.form.settings}/{self.form.port}/settings"))
            return
        if self.mount_problem:
            return
        try:
            self.make(self.form.port)
        except (Refused, OSError) as problem:
            if not self.page:
                raise
            say(f"warning: The example server could not be made. {problem}")

    def mark_again(self):
        """A disk that was full, or a folder that nobody could write to, may be fine by now."""
        if self.mount_problem:
            try:
                places.mark(self.form.settings)
            except Refused as problem:
                self.mount_problem = str(problem)
            else:
                self.mount_problem = ""
                say("WARHOST can write into the Settings Folder now.")

    def make(self, port):
        place = places.new_place(self.form.settings, port)
        places.mark(self.form.settings)
        places.make(self.form.settings, place)
        self.open(place, [*(server.place for server in self.servers.values()), place], new=True)

    def empty_ports(self):
        """The free slots. None in a folder that holds one server itself: there is no place for a second one."""
        if not self.form.many:
            return []
        taken = {*self.servers, *self.closed}
        others = {one.port for one in self.left_out}
        return places.free_ports(self.form.settings, self.form.port, {*taken, *others, self.page.port if self.page else 0}, places.MOST - len(taken))

    def empty_problem(self, port, used):
        """(why this free slot cannot be set up, its code), both empty when it can."""
        if not self.form.write_config:
            return OWN_FILES.format(f"{port}/settings in the Settings Folder"), "settings"
        if self.mount_problem:
            return self.mount_problem, "folder"
        if port in used:
            return advice.port_in_use(port), "port"
        return "", ""

    # The page

    def arrange_page(self, environment, home, run, folders):
        """The page, with its socket open, or None when there will be none. `folders` are the servers' own."""
        form = self.form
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
            say("warning: The WebUI was not found in this image. Update the container. WARHOST goes on without it.")
            return None
        if not run:
            what_to_do = " Remove --user from Extra Parameters, then start the container again." if os.geteuid() else ""
            say(f"warning: WebUI did not start. {RUN} in the container is not writable.{what_to_do} WARHOST goes on without the page.")
            return None
        socket, account = f"{run}/control.sock", page.user()
        try:
            self.control = Control(socket, account and account.pw_gid, {os.geteuid(), account.pw_uid if account else os.geteuid()},
                                   lambda request: self.put(None, "asked", request))
        except OSError as problem:
            say(f"warning: WebUI did not start. Its way to the game server could not be opened ({problem}). WARHOST goes on without the page.")
            return None
        return page.Page(form, port, self.clock, environment, program, socket, version.running(), self.sign_in_values(form, folders))

    @staticmethod
    def sign_in_values(form, folders):
        if not form.password:
            return None
        # With Write Config From Form off the key is only in the owner's own files.
        keys = (ini.read(folder.read_text(f"{path}/login.ini") or "")[0].get("dedicated_key", "") for path in folders)
        return sign_in.derive(form.password, form.key or next(filter(None, keys), "") or secrets.token_hex(32))

    def asked(self, request):
        """Answers the page, or hands the question to the server it is about."""
        port, command = request.server, request.command
        if self.leaving:
            request.answer(refusal("The container is being stopped.", "called_off"))
        elif command == "servers":
            request.answer(self.all_in_short())
        elif port in self.servers:
            self.hand_over(port, request)
        elif port not in self.closed and port not in self.empty_ports():
            request.answer(refusal("This WARHOST has no server on that game port.", "unknown_server"))
        elif command == "state":
            request.answer(self.slot(port))
        elif command == "create" and port not in self.closed:
            self.create(port, request)
        else:
            request.answer(refusal("There is no server that could do that. Set it up first.", "not_set_up"))

    def create(self, port, request):
        self.mark_again()
        problem, code = self.empty_problem(port, ports.all_taken(self.form.port_table))
        # A folder that was put there since the container started is somebody's server, and nothing to write over.
        layout = places.look(self.form.settings, self.form.port)
        there = next((one for one in layout.servers if one.port == port), None)
        try:
            if there:
                self.open(there, [*(server.place for server in self.servers.values()), there])
            elif port in layout.doubles:
                self.close(port, self.double(port, layout.doubles[port]))
            elif problem:
                raise Refused(problem, code)
            else:
                self.make(port)
        except (Refused, OSError) as problem:
            request.answer(refusal(for_the_page(problem, "try again"), getattr(problem, "code", "folder")))
            return
        if port in self.servers:
            self.hand_over(port, request)
        else:
            request.answer(self.slot(port))

    def hand_over(self, port, request):
        server = self.servers[port]
        self.for_one(server, lambda: server.desk.handle(request))

    def slot(self, port, used=None):
        """The state of a slot nobody can start."""
        if port in self.closed:
            return desk.without_server(port, "closed", *self.closed[port], self.page, self.shared.about)
        problem, code = self.empty_problem(port, ports.all_taken(self.form.port_table) if used is None else used)
        return desk.without_server(port, "empty", problem, code, self.since, self.page, self.shared.about)

    def all_in_short(self):
        empty = self.empty_ports()
        used = ports.all_taken(self.form.port_table) if empty else set()
        states = {port: self.slot(port, used) for port in [*self.closed, *empty]}
        for port, server in self.servers.items():
            # Until its own picture is there. One folder with a bad moment must not take the other tiles along.
            states[port] = desk.without_server(port, "closed", "WARHOST cannot read this server's folder right now.", "folder", self.since, self.page, self.shared.about)
            self.for_one(server, lambda: states.update({port: server.desk.picture()}))
        return {"ok": True, "servers": [tile.short(states[port]) for port in sorted(states)], "layout": "many" if self.form.many else "one",
                "folder": "" if self.form.many or not self.form.unraid else places.folder_for_five(self.form.settings),
                "left_out": [{"port": one.port, "folder": places.shown(one.folder)} for one in self.left_out],
                "strays": [{"folder": place, "why": why} for place, why in self.strays],
                "page": self.page.port if self.page else None, **self.shared.about}

    # The main thread

    def put(self, server, kind, what):
        """From any thread. `server` is None for a question of the page, which says itself whom it is for."""
        self.events.put((server, kind, what))
        self.signals.wake()

    def for_one(self, server, act):
        """Does something for one server. Whatever goes wrong there must not end a match on another one. Returns whether it went well."""
        with server.speaking():
            try:
                act()
                return True
            except Exception as problem:
                server.report(problem)
                if self.leaving:
                    # The container has to end, with this server or without it.
                    server.engine.give_up()
                return False

    def carefully(self, act):
        """For what belongs to no single server, such as the page. An error there must not end every match. Returns whether it went well."""
        try:
            act()
            return True
        except Exception as problem:
            self.report(problem)
            return False

    def run(self):
        """Until the container has to end. Returns its exit code."""
        if self.page:
            self.carefully(self.page.tick)
        for port, server in self.servers.items():
            self.for_one(server, lambda: server.engine.boot(always=port == self.first()))
        self.look_at = self.clock.steady() + AGAIN
        while (code := self.exit_code()) is None:
            if not self.carefully(self.turn):
                self.signals.sleep(1)
        if self.page:
            self.page.end()
        work.let_end(1)
        return code

    def exit_code(self):
        """None as long as the container has something to do."""
        engines = [server.engine for _, server in sorted(self.servers.items())]
        codes = [engine.exit_code for engine in engines if engine.exit_code is not None]
        if self.leaving:
            return None if len(codes) < len(engines) else 1 if 1 in codes else AFTER_DOCKER_STOP
        if self.page or not codes or any(engine.exit_code is None and engine.is_busy() for engine in engines):
            return None
        # Without a page nobody could start them again.
        return next((code for code in codes if code), 0)

    def turn(self):
        if self.signals.stop and not self.leaving:
            self.leaving = True
            self.public.call_off()
            for server in self.servers.values():
                self.for_one(server, server.engine.shut_down)
        well = self.take_events()
        if self.waits_for_folders() and self.clock.steady() >= self.look_at:
            self.look_at = self.clock.steady() + AGAIN
            self.look_at_closed()
        if self.somebody_runs():
            self.public.tick()
        for server in list(self.servers.values()):
            well = self.for_one(server, server.engine.tick) and well
        if self.page and not self.leaving:
            self.page.tick()
        programs.collect_orphans()
        if not well:
            # What failed may fail again right away.
            self.signals.sleep(1)
        elif self.events.empty() and self.exit_code() is None:
            self.signals.sleep(self.wait())

    def somebody_runs(self):
        return not self.leaving and any(server.engine.up for server in self.servers.values())

    def waits_for_folders(self):
        return bool(self.closed or self.mount_problem) and not self.leaving

    def wait(self):
        """Seconds until something has to be done, when nothing else happens."""
        due = [server.engine.wait() for server in self.servers.values()]
        if self.page and not self.leaving:
            due.append(self.page.wait())
        if self.somebody_runs():
            due.append(self.public.wait())
        if self.waits_for_folders():
            due.append(max(0, self.look_at - self.clock.steady()))
        return min(due, default=3600)

    def take_events(self):
        well = True
        while not self.events.empty():
            server, kind, what = self.events.get()
            if server is None:
                try:
                    self.asked(what)
                except Exception as problem:
                    what.answer(desk.OWN_ERROR)
                    self.report(problem)
            elif kind == "said":
                well = self.for_one(server, lambda: server.engine.server_said(*what)) and well
            else:
                well = self.for_one(server, lambda: getattr(server.engine, kind)(what)) and well
        return well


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
