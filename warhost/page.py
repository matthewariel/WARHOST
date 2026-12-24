"""The WebUI: its port, the lines about it, and starting it. A page that cannot start never stops the game server."""
import os

from warhost import ports, programs
from warhost.form import LAST_PORT, is_number
from warhost.log import say

DEFAULT_PORT = 11400


def port_of(form):
    """The port the page listens on, and a warning in its place when there is none.

    webui/launch.sh has the same rules and the same sentences.
    """
    if not form.web_port:
        if form.port + 1000 > LAST_PORT:
            return None, "warning: WebUI did not start. Game port plus 1000 is not a port."
        return form.port + 1000, ""
    if not is_number(form.web_port):
        return None, "warning: WebUI did not start. WebUI Port is not a whole number."
    port = int(form.web_port)
    if not 1 <= port <= LAST_PORT:
        return None, f"warning: WebUI did not start. WebUI Port must be from 1 to {LAST_PORT}."
    if port == form.port:
        return None, "warning: WebUI did not start. WebUI Port is the same as Game Port."
    return port, ""


def warn_about_default(form, port):
    if port != DEFAULT_PORT or form.port == 10400:
        return
    better = form.port + 1000
    if better <= LAST_PORT:
        say(f"warning: WebUI Port is still {port} while Game Port is {form.port}. Set WebUI Port to {better}. In Advanced View, set WebUI to "
            f"http://[IP]:[PORT:{better}]/ so the Docker button opens this page.")
    else:
        say(f"warning: WebUI Port is still {port} while Game Port is {form.port}. Game port plus 1000 is not a port. Set WebUI Port to a free port, "
            "and in Advanced View set WebUI to http://[IP]:[PORT:<that port>]/ so the Docker button opens this page.")


def start(form, launcher, environment, pause, again):
    """Starts the page, or finds it still running after Save and restart (`again`). Returns whether the launcher was run."""
    port, problem = port_of(form)
    if problem:
        say(problem)
        return False
    warn_about_default(form, port)
    if not form.web_ui:
        if ports.taken(port, form.port_table):
            say(f"WebUI is off. Port {port} is already in use.")
        else:
            say(f"WebUI is off. Nothing is listening on port {port}.")
        return False
    if not os.access(launcher, os.X_OK):
        say("warning: WebUI launcher was not found. Update the container. The game server will still start.")
        return False
    # The page is on the network, so it never gets the login or the key.
    given = {name: value for name, value in environment.items() if name not in ("EUGEN_LOGIN", "EUGEN_DEDICATED_KEY", "WARHOST_WEBUI_KEEP")}
    given.update(SETTINGS_DIR=form.settings, EXPOSEDPORT=str(form.port), WEB_PORT=str(port))
    if again:
        given["WARHOST_WEBUI_KEEP"] = "1"
    if programs.show([launcher], pause, env=given):
        say("warning: WebUI did not start. See .warhost-webui.log in the settings folder. The game server will still start.")
    return True
