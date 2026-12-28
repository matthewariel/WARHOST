"""One game server of this container, with everything of its own: folder, lock, memory, engine, and what the page asks of it.

supervisor.py has one of these for each game port. What a server does ends here: its problems never reach the others.
"""
import os
from typing import NamedTuple

from warhost import advice, folder, game, ini, lobby, log, mods, places, ports, settings, status, work
from warhost import form as unraid
from warhost.desk import Desk
from warhost.engine import Engine
from warhost.log import Refused, Troubles, say
from warhost.memory import Memory
from warhost.public_ip import UNKNOWN, PublicIP
from warhost.steam import Steam
from warhost.updates import EMPTY_FOR, EVERY, Updates

# Files of v1.22 that nothing reads any more. This WARHOST never writes them.
LEFT_OVER = (".warhost-status", ".warhost-supervisor.pid", ".warhost-upstream.pid", ".warhost-webui.pid", ".warhost-webui.ready", ".warhost-webui.log")


def seconds(text, default):
    """The test seams WARHOST_STATUS_POLL, WARHOST_STATUS_HEARTBEAT, WARHOST_MOD_CHECK and WARHOST_EMPTY_FOR. One that makes no sense must not stop the server."""
    return int(text) if unraid.is_number(text) and int(text) >= 1 else default


class Running(NamedTuple):
    """The settings the game server was started with."""
    lobby: dict
    versions: dict
    counts_ai: bool
    address: str


class Parts:
    """The files, ports and Steam behind the engine. See Engine for when each is used."""

    def __init__(self, form, arguments, environment, clock, memory, lists, place, events, public):
        self.form, self.arguments, self.environment, self.clock = form, arguments, environment, clock
        self.memory, self.catalog, self.place, self.put, self.public = memory, lists, place, events, public
        self.heartbeat = seconds(environment.get("WARHOST_STATUS_HEARTBEAT", ""), 300)
        # Without this WARHOST does not write the numbers, so there is nothing to restart for.
        self.follows_mods = form.write_config
        self.url, self.pins, self.published, self.still_there = "", {}, None, lambda: None

    def where(self):
        return f": {self.url}" if self.url else ""

    def mod_name(self, mod):
        name = self.catalog.name(mod) or self.memory.mods.get(mod, {}).get("title", "")
        return f"{name} ({mod})" if name else f"Workshop item {mod}"

    def port_taken(self):
        return ports.taken(self.form.port, self.form.port_table)

    def port_problem(self):
        return Refused(advice.port_in_use(self.form.port), "port", over=lambda: not self.port_taken())

    def steam(self, called_off):
        return Steam(self.form.settings, self.environment, called_off)

    def job(self, function, kind):
        """Runs beside the main thread, and comes back to it as an event."""
        return work.Job(function, lambda job: self.put(kind, job))

    def prepare(self, has_page):
        self.pins = self.memory.pins()
        about = {mod: dict(found) for mod, found in self.memory.mods.items()}
        last = self.memory.address

        def look(called_off):
            self.still_there()
            if not self.public.find(called_off):
                if not last:
                    raise Refused(UNKNOWN, "address", over=self.public.turned_up)
                say("warning: The public IP address could not be looked up, so the server gets the one of its last start.")
            return settings.prepare(self.form, mods.Lookup(self.form.settings, self.steam(called_off), self.catalog, about, has_page))
        return self.job(look, "prepared")

    def publish(self, new):
        if self.memory.pins() != self.pins:
            # The owner pinned a mod, or let one follow, while Steam was asked. `new` knows nothing of that.
            raise settings.Changed
        self.still_there()
        settings.publish(self.form, new)
        self.published = self._variables()
        for mod, found in new.found.items():
            about = self.memory.about(mod)
            about.pop("note", None)
            about.pop("pin", None)
            about.update({name: value for name, value in found.items() if value})
            if found.get("version"):
                about["checked"] = int(self.clock.now())
        self.memory.address = self.public.found or self.memory.address
        self.memory.save()

    def is_current(self):
        """Whether variables.ini still is what publish() left. A save in between may have brought a mod without its number."""
        return not self.follows_mods or self._variables() == self.published

    def has_moved(self, running):
        """Whether the provider has given this house another address since that start."""
        return bool(self.public.found) and running.address != self.public.found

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
        return Running(lobby.read(text, decks), dict(mods.split(values.get("ModList", ""))), lobby.counts_ai(values, decks),
                       self.public.typed or self.memory.address)


class Shared(NamedTuple):
    """What all servers of the container have in common."""
    form: unraid.Form
    arguments: list
    environment: dict
    clock: object
    lists: object
    run: str | None         # /run/warhost, or None when there is nowhere to write
    page: object
    about: dict
    sample: str
    public: PublicIP
    put: object             # put(server, kind, what), from any thread


class Server:
    """Takes the folder and gets everything ready. A Refused says why that cannot be, and then nothing is left open."""

    def __init__(self, shared, place, first, new=False):
        """`place` is a places.Found. `first` is the one an owner's own -statusfile counts for. `new` makes the example."""
        form = shared.form._replace(port=place.port, settings=place.settings)
        self.port, self.place, self.name, self.report = place.port, place, place.port if form.many else None, Troubles(shared.clock).report
        with self.speaking():
            self.lock = folder.lock(form)
            try:
                self._open(shared, form, first, new)
            except BaseException:
                os.close(self.lock)
                raise

    def _open(self, shared, form, first, new):
        folder.check_writable(form.settings)
        folder.sweep(form.settings)
        run = f"{shared.run}/{self.port}" if form.many else shared.run
        if form.many:
            os.makedirs(run, mode=0o755, exist_ok=True)
        # In a folder for many servers nobody can tell whether a container still ran this one.
        self.memory = Memory(form.settings, self.port, new, ran_before=not form.many)
        self.memory.clear_older_release(LEFT_OVER if run else LEFT_OVER[1:])
        self._remember(form, new)

        def put(kind, what):
            shared.put(self, kind, what)

        def still_there():
            places.check(shared.form.settings, self.place)
        arguments = shared.arguments if first else status.without_own_file(shared.arguments)
        parts = Parts(form, arguments, shared.environment, shared.clock, self.memory, shared.lists, run, put, shared.public)
        parts.url, parts.still_there = shared.page.url() if shared.page else "", still_there
        environment = shared.environment
        process = game.Game(form, self._for_game(environment, form), self.lock, lambda *said: put("said", said), run if form.many else None)
        self.engine = Engine(shared.clock, self.memory, process, parts, shared.page is not None, seconds(environment.get("WARHOST_STATUS_POLL", ""), 5),
                             Updates(shared.clock, self.memory, seconds(environment.get("WARHOST_MOD_CHECK", ""), EVERY),
                                     seconds(environment.get("WARHOST_EMPTY_FOR", ""), EMPTY_FOR), parts.follows_mods))
        self.desk = Desk(form, self.engine, self.memory, shared.clock, shared.lists, shared.page, shared.about, shared.sample, still_there)

    def _remember(self, form, new):
        """Auto start is written down before anything else. Without that, the next start of the container would take a new server for an old one."""
        if new:
            self.memory.save()
            if self.memory.unsaved:
                raise Refused("Could not write the settings of the new server. Check that the Settings Folder is writable and has free space, then try again.",
                              "folder")
            settings.replace(form, [("variables.ini", lobby.SEED, settings.mode_for_owner(form)), (settings.DECKS, settings.NO_DECKS, settings.mode_for_owner(form))])
        elif self.memory.example and ini.read(folder.read_text(settings.path_of(form)) or "")[0].get("ServerName", lobby.DEFAULT_NAME) != lobby.DEFAULT_NAME:
            # Somebody has given it a name by hand. Nothing less counts, or WARNO's list would fill up with servers of the default name:
            # a power cut can leave an empty file, and a later WARHOST may have other example settings.
            self.memory.example = False
        self.memory.save()

    @staticmethod
    def _for_game(environment, form):
        # What only WARHOST reads stays here. The old lobby fields would reach nobody who wants them.
        given = {name: value for name, value in environment.items() if name not in (*unraid.OLD_LOBBY_FIELDS, "WARHOST_WEBUI_KEEP", "WEB_PASSWORD")}
        if form.many:
            given["EXPOSEDPORT"] = str(form.port)
        if "SETTINGS_DIR" in environment:
            given["SETTINGS_DIR"] = form.settings
        return given

    def speaking(self):
        """Around everything that is done for this server, so that its lines in the log say so."""
        return log.about(self.name)
