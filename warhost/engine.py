"""The state machine: when the game server starts, stops, and starts again.

    stopped --> starting --> running --> stopping --> stopped        Start, Stop, "when everyone has left"
                   |   ^        |            |
                   |   |        |            '--> starting            Save and restart, a newer mod
                   v   |        v
                   failed <-----'                                     refused, or ended by itself

Everything here runs on the main thread and returns at once. Slow work (asking Steam) runs beside it as a
work.Job and comes back through prepared() and checked(). The clock, the game server and `parts` (files,
ports, Steam) are given, so tests/engine_test.py runs all of this without waiting and without a server.
"""
from warhost.log import Refused, as_refused, complain, for_the_page, say
from warhost.settings import Changed
from warhost.updates import FRESH, Empty, Updates

STARTING, RUNNING, STOPPING, STOPPED, FAILED = "starting", "running", "stopping", "stopped", "failed"
AFTER_DOCKER_STOP = 143

# What a preparation is for.
START, RESTART, EMPTIED, UPDATE, MOVED = "start", "restart", "emptied", "update", "moved"
# What follows once the server is down. BEGIN looks at the settings again, LAUNCH has just done that.
LAUNCH, BEGIN, REST, LEAVE = "launch", "begin", "rest", "leave"

# After a server that ended by itself.
PAUSES = (5, 20, 60)
ENDS, WITHIN = 3, 600
# A server that has run this long has proven itself, and the pauses start small again.
STEADY = 3600

# The page asks for news of all mods whenever somebody looks at them.
CHECK_AGAIN, CHECK_FAILED = 30 * 60, 5 * 60

# How often WARHOST looks whether a port is free again or a disk has room, and tries to save warhost.json again.
AGAIN = 30

# The first tries after a start often fail. After this long it is a problem.
FAILING_FOR = 60
OFFLINE = ("The server cannot reach Eugen's matchmaking, so nobody can find it. Check the Eugen login and dedicated key, whether more than "
           "5 servers use them, and whether this host may open connections to the internet.")

KILL_TIME = 5
PORT_TIME = 5
# Eugen's server says when its lobby is open. If he changes those words, this much time has to do.
OPEN_TIME = 30
NOBODY_KNOWS = ("With computer players WARHOST cannot tell when everyone has left, because Eugen's server counts them like people. "
                "{} it now, or later when you know that nobody is in.")
RESTARTING = "Restarting the dedicated server to load variables.ini."


def nobody(_):
    """For a restart nobody waits for."""


class Engine:
    def __init__(self, clock, memory, game, parts, has_page, look_every=5, updates=None):
        self.clock, self.memory, self.game, self.parts = clock, memory, game, parts
        # Without a page nobody could press Start, so there a failure is the end for this server, and for the container when no other one runs.
        self.has_page, self.look_every = has_page, look_every
        self.exit_code = None
        self.updates, self.empty = updates or Updates(clock, memory, follows=parts.follows_mods), Empty(clock)
        self.job = self.check = None
        self.purpose, self.answer, self.reasons = START, nobody, {}
        self.then, self.ends, self.tries, self.retry_at = REST, [], 0, None
        self.steam_was_silent, self.save_at, self.check_again = False, 0, 0
        # Whether the owner wants it stopped once everyone has left.
        self.stopping_when_empty = False
        # `up` from the start of the process until its end has been dealt with.
        self.up, self.port_until, self.running = False, 0, None
        self._forget_server()
        self._turn(STOPPED)

    def _forget_server(self):
        self.running = self.reporter = self.report = None
        self.told_moved = False
        self.matchmaking, self.failing_since, self.told_offline = "unknown", None, False
        # Whether the owner wants this server to restart once everyone has left. A restart for any other reason does it, too.
        self.restart_asked = False
        self.empty.forget()

    def _turn(self, state, problem="", code="", mod=""):
        self.state, self.step = state, ""
        self._note(problem, code, mod)
        self.since, self.retry_at, self.starts_again_at, self.over = int(self.clock.now()), None, None, None

    def _note(self, problem="", code="", mod=""):
        """What the page shows as the problem of this server, and the mod that is to blame."""
        self.problem, self.problem_code, self.problem_mod = problem, code, mod

    def _try_in(self, seconds, over=None):
        """For a failed server: starts it again by itself, and with `over` only once that says that nothing is in the way any more."""
        self.retry_at, self.starts_again_at, self.over = self.clock.steady() + seconds, int(self.clock.now()) + seconds, over

    # What the owner and the container ask for. A Refused is the answer when it cannot be.

    def boot(self, always=True):
        """The container has started. Without a page nobody could press Start, so there `always` starts a server that has no Auto start, too.
        The example starts for nobody but the owner."""
        memory = self.memory
        if not memory.example and (memory.auto_start or not self.has_page and always):
            self._begin()
        elif memory.broken:
            stays_off = "warhost.json in the settings folder could not be read, so WARHOST does not know whether this server starts by itself. It stays off until you press Start"
            self._turn(STOPPED, f"{stays_off}.", "settings")
            say(f"{stays_off} on its page{self.parts.where()}.")
        elif self.has_page:
            what = "This is the example server" if memory.example else "Auto start is off"
            say(f"{what}, so it stays off until you press Start on its page{self.parts.where()}.")
        elif memory.example:
            say(f"This is a new server with example settings, so it was not started. Turn the WebUI on to set it up. Without the WebUI, change "
                f"ServerName in {self.parts.form.settings}/variables.ini, then restart the container.")
        else:
            say("Auto start is off, so this server was not started. Turn the WebUI on to change that.")

    def start(self):
        self.stopping_when_empty = False
        if self.memory.example:
            # Whoever starts it has made it his own.
            self.memory.example = False
            self.memory.save()
        if self.state in (STOPPED, FAILED):
            self.ends, self.tries = [], 0
            self._begin()
        elif self.state == STOPPING and self.then == REST:
            self.then = BEGIN

    def stop(self):
        self.stopping_when_empty = False
        self._call_off("The restart was called off, because the server was stopped.")
        if self.state == STOPPING:
            self.then = REST
        elif self.up:
            say("Stopping the dedicated server, as asked on the page.")
            self._stop_server(REST)
        elif self.state != STOPPED:
            self._turn(STOPPED)

    def stop_when_empty(self):
        if not self.up or self.state != RUNNING:
            self.stop()
            return
        if self.running.counts_ai:
            raise Refused(NOBODY_KNOWS.format("Stop"), "counts_ai")
        self._call_off("The restart was called off, because the server is to stop once everyone has left.")
        self.stopping_when_empty = True
        self.restart_asked = False
        # What was seen before may be old: somebody can have come in since. Two new reports have to say that nobody is in.
        self.empty.forget()
        say("The dedicated server stops once everyone has left, as asked on the page.")

    def keep_running(self):
        if self.stopping_when_empty:
            self.stopping_when_empty = False
            say("The dedicated server keeps running. It no longer stops once everyone has left.")
        if self.restart_asked:
            self.restart_asked = False
            if self.purpose == EMPTIED:
                self._call_off("")
            say("The dedicated server keeps running. It no longer restarts once everyone has left.")

    def need_no_restart(self):
        if self.job and self.purpose == RESTART:
            raise Refused("A restart is on its way already. Give it a moment.", "busy")

    def is_restarting(self):
        """From the wish for a restart until the old server is down. Then it is a start like any other."""
        return bool(self.up and (self.job and self.purpose == RESTART or self.state == STOPPING and self.then in (LAUNCH, BEGIN)))

    def restart(self, answer=nobody):
        """`answer` is called with None once the server goes down, or with a Refused when the settings would not start."""
        self.need_no_restart()
        if self.up and self.state != STOPPING:
            # A restart that is refused leaves "when everyone has left" as it was.
            if self.job:
                # The settings are being looked at for a newer mod. The same look does for this.
                self.purpose, self.answer = RESTART, answer
            else:
                self._prepare(RESTART, answer)
            return
        self.stopping_when_empty = False
        if self.state == STOPPING:
            self.then = BEGIN
        elif self.state == STARTING:
            self._call_off("")
            self._begin()
        else:
            self.start()
        answer(None)

    def restart_when_empty(self):
        """For settings that can wait for the last player. They are looked at then, because until then they may change again."""
        self.need_no_restart()
        if not self.up or self.state != RUNNING:
            self.restart()
            return
        if self.running.counts_ai:
            raise Refused(NOBODY_KNOWS.format("Restart"), "counts_ai")
        self.stopping_when_empty = False
        self._note()
        self.restart_asked = True
        # As with a stop: what was seen before may be old.
        self.empty.forget()
        say("The dedicated server restarts once everyone has left, as asked on the page.")

    def settings_changed(self):
        """What a restart was refused for may be repaired now."""
        if self.state == RUNNING:
            self._note()

    def shut_down(self):
        """docker stop."""
        self._call_off("The container stops.")
        if self.check:
            self.check.call_off()
        if not self.up:
            self.exit_code = AFTER_DOCKER_STOP
        elif self.state == STOPPING:
            self.then = LEAVE
        else:
            self._stop_server(LEAVE)

    def is_busy(self):
        return self.state != STOPPED

    def give_up(self):
        """Something went wrong while the container ends. It must end all the same."""
        if self.up:
            self.game.end(KILL_TIME)
        self.exit_code = 1

    def _call_off(self, why):
        if self.job:
            self.job.call_off()
            self.job, answer = None, self.answer
            self.answer = nobody
            answer(Refused(why, "called_off"))

    # Getting ready and starting

    def _begin(self):
        self._turn(STARTING)
        self.step = "mods"
        if self.parts.port_taken():
            # Nothing is asked or written for a start that cannot work.
            self._refused(self.parts.port_problem())
        else:
            self._prepare(START)

    def _prepare(self, purpose, answer=nobody):
        self.purpose, self.answer = purpose, answer
        self.job = self.parts.prepare(self.has_page)

    def prepared(self, job):
        """The settings have been looked at and the mods looked up."""
        if job is not self.job:
            return
        self.job, problem = None, job.problem
        if not problem:
            try:
                self.parts.publish(job.result)
            except Changed:
                self._prepare(self.purpose, self.answer)
                return
            except Exception as fault:
                problem = as_refused(fault)
        purpose, answer, self.answer = self.purpose, self.answer, nobody
        if purpose == START:
            if problem:
                self._refused(problem)
            else:
                self._launch(wait=0)
        elif purpose == RESTART:
            if problem:
                complain(f"The restart was not made, and the dedicated server goes on as it is: {problem}")
            else:
                self.stopping_when_empty = False
                self._stop_server(LAUNCH)
            answer(problem)
        elif purpose == EMPTIED:
            self._restart_emptied(problem)
        elif purpose == MOVED:
            self._restart_moved(problem)
        elif problem:
            complain(f"The restart for a newer mod was not made, and the dedicated server goes on as it is: {problem}")
            self.updates.put_off()
        else:
            self._restart_for_update(self.parts.versions(job.result))

    def _restart_emptied(self, problem):
        """Everything is ready for the restart the owner wanted once nobody is in."""
        if problem:
            text = f"The restart was not made, and the dedicated server goes on as it is: {problem}"
            complain(text)
            self.restart_asked = False
            self._note(text, "mod" if problem.mod else "restart", problem.mod)
        elif self.state == RUNNING and self._still_empty():
            say("Everyone has left, so the dedicated server restarts, as asked on the page.")
            self._stop_server(LAUNCH)

    def _restart_moved(self, problem):
        """Everything is ready for the restart with the new public address."""
        if problem:
            complain(f"The restart for the new public IP address was not made, and the dedicated server goes on as it is: {problem}")
            self.updates.put_off()
        elif self.has_moved() and self._still_empty():
            self.updates.restarted({"address": ""})
            say("Nobody is in, so the dedicated server restarts with the new public IP address.")
            self._stop_server(LAUNCH)

    def _refused(self, problem):
        """This start cannot be. With a page the owner can repair it there, and what passes by itself needs nobody."""
        stays = self.has_page
        text = for_the_page(problem, "press Start again") if stays else str(problem)
        if stays and problem.over:
            text += f" WARHOST looks every {AGAIN} seconds, and starts the server by itself once that is over."
        complain(text)
        self._turn(FAILED, text, problem.code, problem.mod)
        if not stays:
            self.exit_code = 1
        elif problem.over:
            self._try_in(AGAIN, problem.over)

    def _launch(self, wait):
        """`wait` is how long the port of the server before may need."""
        if self.state != STARTING:
            self._turn(STARTING)
        self.step, self.port_until = "starting", self.clock.steady() + wait
        self._start_server()

    def _start_server(self):
        now = self.clock.steady()
        if self.parts.port_taken():
            if now >= self.port_until:
                self._refused(self.parts.port_problem())
            return
        if not self.parts.is_current():
            say("The settings were changed meanwhile, so they are looked at once more.")
            self._begin()
            return
        self._forget_server()
        try:
            arguments, self.reporter = self.parts.arrange()
            self.running = self.parts.running()
            self.game.start(arguments, self.running.address)
        except Exception as problem:
            self._forget_server()
            self._refused(as_refused(problem))
            return
        self.up, self.step, self.started = True, "opening", now
        self.open_by, self.look_at = now + OPEN_TIME, now + 0.1
        self.updates.looked()

    def server_said(self, run, kind, text):
        """A line of the server's own log that WARHOST knows. `run` tells an old server's last words from the new one's."""
        if not self.up or run != self.game.runs:
            return
        if kind == "open" and self.state == STARTING:
            self._turn(RUNNING)
        elif kind == "matchmaking":
            if text == "failing":
                self.failing_since = self.failing_since or self.clock.steady()
            elif text == "connected":
                self.failing_since = None
                if self.told_offline:
                    self.told_offline = False
                    say("The server reaches Eugen's matchmaking again. Players can find it.")
            # It tries again every few seconds. That does not make things better yet.
            if not (text == "connecting" and self.matchmaking == "failing"):
                self.matchmaking = text

    def is_offline(self):
        """It runs, and Eugen's matchmaking has not answered it for a while."""
        return self.state == RUNNING and self.failing_since is not None and self.clock.steady() - self.failing_since >= FAILING_FOR

    # Stopping

    def _stop_server(self, then):
        self.then, self.stop_began, self.stuck = then, self.clock.steady(), False
        self._turn(STOPPING)
        self.game.end(0)

    def _stopping(self):
        if self.game.alive():
            spent = self.clock.steady() - self.stop_began
            self.game.end(spent)
            if spent > KILL_TIME and not self.stuck:
                self.stuck = True
                self._note("The dedicated server does not end, not even by force. Restart the container, which stops all its servers.", "ended")
                complain(self.problem)
                if self.then == LEAVE or not self.has_page:
                    self.exit_code = 1
            return
        self.up = False
        self._forget_server()
        if self.then == LEAVE:
            self.exit_code = AFTER_DOCKER_STOP
        elif self.then == REST:
            self._turn(STOPPED)
            next_time = "It starts again with the container, because Auto start is on." if self.memory.auto_start else "It stays off until you press Start."
            say(f"The dedicated server is stopped. {next_time}")
        elif self.then == BEGIN:
            say(RESTARTING)
            self._begin()
        else:
            say(RESTARTING)
            self._launch(PORT_TIME)

    def _ended(self):
        """The server is gone and nobody asked for it."""
        words, fatal = self.game.last_words(), self.game.fatal
        ran = self.clock.steady() - self.started
        self.up = False
        self._forget_server()
        if not self.has_page:
            say(f"The dedicated server ended by itself {words}, so this container stops too." if not self.parts.form.many else
                f"The dedicated server ended by itself {words}. Without the WebUI it stays off until the container restarts.")
            self._turn(FAILED)
            self.exit_code = self.game.exit_status()
            return
        said = f" It said: {fatal}." if fatal else ""
        if self.job:
            # The settings are being looked at for a restart, so that is what comes next.
            self.stopping_when_empty = False
            say(f"The dedicated server ended by itself {words}.")
            self._turn(STARTING)
            self.step, self.purpose, answer, self.answer = "mods", START, self.answer, nobody
            answer(None)
            return
        if self.stopping_when_empty:
            self.stopping_when_empty = False
            say(f"The dedicated server ended by itself {words}. It was to stop anyway, so it stays stopped.")
            self._turn(STOPPED)
            return
        now = self.clock.steady()
        self.ends = [end for end in self.ends if now - end < WITHIN] + [now]
        self.tries = 1 if ran >= STEADY else self.tries + 1
        if len(self.ends) >= ENDS:
            problem = f"The game server ended by itself {len(self.ends)} times within 10 minutes, the last time {words}.{said} Press Start to try again."
            self._turn(FAILED, problem, "ended")
        else:
            pause = PAUSES[min(self.tries, len(PAUSES)) - 1]
            problem = f"The game server ended by itself {words}.{said} WARHOST starts it again in {pause} seconds."
            self._turn(FAILED, problem, "ended")
            self._try_in(pause)
        say(problem.replace("game server", "dedicated server", 1))

    # Mods while the server runs

    def _look_for_updates(self):
        if self.updates.check_is_due() and not self.check:
            if self.running.versions:
                self.check = self.parts.look_again(list(self.running.versions))
            self.updates.looked()

    def check_mods(self):
        """Somebody looks at the mods on the page, which shows all of them, also those this server never had."""
        now = self.clock.steady()
        if self.check or now < self.check_again:
            return
        self.check_again = now + CHECK_AGAIN
        running = list(self.running.versions) if self.running else []
        self.check = self.parts.look_again(list(dict.fromkeys([*self.parts.shown_mods(), *running])))
        if self.up and self.state == RUNNING:
            self.updates.looked()

    def checked(self, job):
        """Steam was asked for newer versions. The result is {id: what is new}, or None when it did not answer."""
        if job is not self.check:
            return
        self.check = None
        if job.problem or job.result is None:
            if not self.steam_was_silent:
                say(f"Steam did not answer the look for newer mods. {'WARHOST asks again in about 30 minutes.' if self.up else 'The next start asks again.'}")
            self.steam_was_silent, self.check_again = True, min(self.check_again, self.clock.steady() + CHECK_FAILED)
            return
        self.steam_was_silent = False
        before = self.updates.pending(self.running.versions) if self.running else {}
        # The time of a check without news is not worth waking the owner's disks for. It gets there with the next thing that is.
        is_news = any(self.memory.about(mod).get(name, "") != value for mod, about in job.result.items() for name, value in about.items())
        for mod, about in job.result.items():
            self.memory.about(mod).update({**about, "checked": int(self.clock.now())})
        if is_news:
            self.memory.save()
        if self.running:
            for mod, version in self.updates.pending(self.running.versions).items():
                if before.get(mod) != version:
                    what_next = ("Players with the new one are refused until you restart it." if self.running.counts_ai else
                                 "It restarts by itself once nobody has been in for 2 minutes.")
                    say(f"{self.parts.mod_name(mod)} is now Version {version} on Steam, and this server runs {self.running.versions[mod]}. {what_next}")

    def restarts_when_empty(self):
        return bool(self.state == RUNNING and not self.running.counts_ai and not self.stopping_when_empty
                    and (self.restart_asked or self.updates.allowed(self.running.versions) or self.has_moved() and self.updates.may_restart()))

    def _restart_for_update(self, versions):
        """Everything is ready. Somebody may have come in while Steam was asked."""
        if self.state != RUNNING or not self._still_empty():
            return
        runs = self.running.versions
        # A mod that was switched off since then is no longer among them, and leaving it out takes a restart as well.
        reasons = {mod: versions.get(mod, new) for mod, new in self.reasons.items() if versions.get(mod) != runs.get(mod)}
        if not reasons:
            self.updates.put_off()
            return
        self.updates.restarted({**self.reasons, **reasons})
        for mod, version in reasons.items():
            say(f"{self.parts.mod_name(mod)} went from Version {runs[mod]} to {version} on Steam. Nobody is in, so the dedicated server restarts for it.")
        self._stop_server(LAUNCH)

    # A new public address while the server runs

    def has_moved(self):
        """The server still tells players the address it was started with, so nobody new finds the way in."""
        return self.state == RUNNING and self.parts.has_moved(self.running)

    def _look_at_address(self):
        """Returns whether a restart is on its way."""
        if not self.has_moved():
            return False
        by_itself = not self.running.counts_ai and self.updates.may_restart()
        if not self.told_moved:
            self.told_moved = True
            what_next = "It restarts by itself once nobody has been in for 2 minutes." if by_itself else "Restart it when nobody is in."
            say(f"The public IP address of your internet connection has changed. New players cannot get in before this server restarts. {what_next}")
        if by_itself and self.updates.is_quiet(self.empty):
            self._prepare(MOVED)
            return True
        return False

    # Time passes

    def _look(self):
        """Reads what the server says about itself."""
        self.look_at = self.clock.steady() + self.look_every
        if self.is_offline() and not self.told_offline:
            self.told_offline = True
            say(f"warning: {OFFLINE}")
        if not self.reporter:
            return
        report, before = self.reporter.look(), self.phase()
        if report or self.report and self.clock.now() - self.report.stamp > FRESH:
            self.report = report
        self.empty.see(report)
        if self.state == RUNNING and self.phase() != before:
            self.since = int(self.clock.now())

    def _still_empty(self):
        """Right before the server goes down, because the last look may be some seconds old."""
        self._look()
        return self.empty.sure()

    def phase(self):
        """The state in the page's words."""
        if self.state != RUNNING:
            return self.state
        return "match" if self.report and self.report.playing else "lobby"

    def tick(self):
        """Does whatever is due. Called after every wait and every message."""
        if self.exit_code is not None:
            return
        now = self.clock.steady()
        if self.memory.unsaved and now >= self.save_at:
            self.save_at = now + AGAIN
            self.memory.save()
        if self.state == STOPPING:
            self._stopping()
        elif self.up and not self.game.alive():
            self._ended()
        elif self.state == STARTING and self.step == "starting":
            self._start_server()
        elif self.state == STARTING and self.up and now >= self.open_by:
            self._turn(RUNNING)
        elif self.state == FAILED and self.retry_at is not None and now >= self.retry_at:
            if self.over and not self.over():
                self._try_in(AGAIN, self.over)
            else:
                self._begin()
        if self.exit_code is not None or not self.up or self.state == STOPPING:
            return
        if now >= self.look_at:
            self._look()
        if self.state != RUNNING:
            return
        if self.stopping_when_empty:
            # During the look before a restart somebody wants the server back, so that comes first.
            if not self.job and self.empty.sure() and self._still_empty():
                self.stopping_when_empty = False
                say("Everyone has left, so the dedicated server stops, as asked on the page.")
                self._stop_server(REST)
            return
        self._look_for_updates()
        if self.restart_asked:
            if not self.job and self.empty.sure():
                self._prepare(EMPTIED)
            return
        if not self.job and self._look_at_address():
            return
        if not self.job and not self.running.counts_ai:
            self.reasons = self.updates.due(self.running.versions, self.empty)
            if self.reasons:
                self._prepare(UPDATE)

    def wait(self):
        """Seconds until tick() has something to do, when nothing else happens."""
        if self.exit_code is not None:
            return 3600
        due = [self.save_at] if self.memory.unsaved else []
        if self.state == STOPPING:
            due.append(self.clock.steady() + 0.25)
        elif self.state == STARTING and self.step == "starting":
            due.append(self.clock.steady() + 0.1)
        elif self.state == FAILED and self.retry_at is not None:
            due.append(self.retry_at)
        if self.up and self.state != STOPPING:
            due.append(self.look_at if self.reporter else self.clock.steady() + 3600)
            if self.state == STARTING:
                due.append(self.open_by)
            elif self.updates.next_check is not None and not self.stopping_when_empty:
                due.append(self.updates.next_check)
        return max(0, min(due) - self.clock.steady()) if due else 3600
