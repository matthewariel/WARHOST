# Install WARHOST on Unraid

From nothing to a WARNO server your friends can join. It is written for Unraid 7. For any other machine with Docker, see the [README](../README.md#other-docker-hosts).

## 1. Get a login and key from Eugen

Email `eugsupport@eugensystems.com`, name the email address of your EugNet account, and ask for a dedicated-server login and key for WARNO. Eugen does not say how long the answer takes. A dedicated key from another Eugen game works too. One pair runs up to five servers.

You get a **login** and a **key**. The login is not always your email address, so use it exactly as it stands in the reply.

## 2. Prepare your network

1. Give your Unraid server a fixed address in your home network, usually a DHCP reservation in the router.
2. On the router, forward port `10400` to that address **as both TCP and UDP**. Eugen's server needs both.
3. Find your **public IP address** at <https://www.whatismyip.com/>, from a device in the same network.

Compare that address with the WAN address your router shows. If they are different, there is another router or your provider's own network in between (often an address from `100.64.` to `100.127.`), and the forward does not reach you. Forward the port on the other router too, or ask your provider for a public address.

When your public address changes, the form needs the new one.

## 3. Install the container

In the **Apps** tab, search for **WARHOST** and choose **Install**. The form opens with most fields filled in.

| Field | First server |
| --- | --- |
| Settings Folder | Keep. |
| Eugen Login, Eugen Dedicated Key | From Eugen's reply. |
| Public WAN IP | Your public address from step 2, only the number. |
| Game Port | Keep `10400`, or the port you forwarded. |
| WebUI, WebUI Port | Keep `true` and `11400`. |
| WebUI Password | A password for the page, or empty. [What it does](../README.md#password). |

If you change Game Port, put the same number into the Settings Folder path. Then choose **Apply**.

## 4. Open the page

On the **Docker** tab, click the container and choose **WebUI**. The page shows your server with `In lobby`. That is a 2v2 on Hesse with the name `WARHOST - Default Server Name`.

1. Pick a map on the **Maps** tab. If it belongs to a map pack, the pack is switched on with it.
2. Give the server a name on the **Match rules** tab. This is what your friends look for.
3. Choose **Save and restart** in the bar at the bottom.

Under the map, `WARNO online` has to say `Connected`. If it does not, the page says what to check.

The container's log (click the container, **Logs**) starts like this:

```text
This is WARHOST 1.30.
Wrote WARNO settings for WARHOST - Default Server Name on port 10400. Map _2x2_Hesse_2vs2_CONQ. Key last 4 XXXX.
Next container on this host: Game Port 10401, WebUI Port 11401, settings folder /mnt/user/appdata/warno/10401/settings, and a different server name in the WebUI. In Advanced View, set WebUI to http://[IP]:[PORT:11401]/ so the Docker button opens that page.
WebUI listening on http://10.0.1.50:11400/.
```

Later starts say `Kept variables.ini for` instead of `Wrote WARNO settings for`. The lines of Eugen's own server are in between, and [some of them look like errors but are normal](../README.md#logs).

## 5. Join it

The server is found by its name, so give it one of your own first (step 4).

1. Start WARNO on a PC in your home network and look for that name in the server browser. If it is there, the login, the key, and the way out to Eugen are fine. Some routers do not let you reach your own public address from inside your home. Then you may not be able to join, or see the server at all, although it works for everybody else.
2. Ask somebody outside your home to join. Only that shows that the port forward and the public address are right.

If the server has mods, everybody has to subscribe to them in the Steam Workshop and enable them in WARNO's Mod Center.

## More servers

[The README](../README.md#a-second-server) has the fields that have to differ. The log suggests numbers in the line `Next container on this host`, but it does not look at your other containers. Take the next number that none of your other servers uses.

## Add the password to an existing container

Unraid keeps the form a container was made with, so a container from before 1.30 does not show the new field. Add it once per container:

1. **Docker** tab, click the container, **Edit**.
2. At the bottom choose **Add another Path, Port, Variable, Label or Device**.
3. Config Type: `Variable`. Name: `WebUI Password`. Key: `WEB_PASSWORD`. Value: your password.
4. **Add**, then **Apply**. The container restarts, which ends a match on it.

To open the page to everybody at home again, empty the field.

## Upgrading from an older version

On the **Docker** tab, update every WARHOST container. Each one restarts once, so do it when nobody is playing. The name, map, mods, and pins stay, and so does the page's address. You do not have to fill in anything.

What is different after 1.22:

- The page is new. Servers that are not updated yet stand on it as `Older WARHOST`.
- Every server has Start and Stop. One you stop there stays stopped, also after an update or a reboot of Unraid. Starting the container then only starts the page.
- A server restarts by itself for a newer mod when nobody is in. [Pin the mod](../README.md#maps-and-mods) if you do not want that.
- A lobby against AI that was saved on the old page opened without any AI. Change something on the **Match rules** tab, such as the server name, and press **Save and restart**. That repairs it.
- The file `.warhost-status` is no longer in the settings folder. If something of yours reads it, it is now `/run/warhost/status` in the container.

A container set to `ghcr.io/suchamoneypit/warhost` finds no update. Change its Repository to `ghcr.io/matthewariel/warhost:latest` and Apply.

## Going back

Edit the container, change **Repository**, and Apply:

| Repository | What you get |
| --- | --- |
| `ghcr.io/matthewariel/warhost:1.22` | The last version before the new page |
| `ghcr.io/matthewariel/warhost:1.30` | WARHOST 1.30, rebuilt when Eugen has a new server |
| `ghcr.io/matthewariel/warhost:1.30-` and a day | One image that never changes. The names are on the [package page](https://github.com/matthewariel/WARHOST/pkgs/container/warhost) |
| `ghcr.io/matthewariel/warhost:latest` | The newest version, with updates |

Your settings keep working in 1.22, and the page looks old again. That version knows no password, so anybody at home can open the page. It knows no Stop, so a server you had stopped starts. It looks for new mod versions only at a start.

Only `:latest` brings you new versions of WARHOST, so set it back later.

## Troubleshooting

The page says most of this itself. In the log, look for these lines. `...` stands for the rest of the line.

### The container stops at once

| Last line in the log | What to do |
| --- | --- |
| `Set Public WAN IP.`, `Set your Eugen login.`, or `Set your Eugen dedicated key.` | Edit the container and fill in that field. |
| `Public WAN IP still has the example text...` | Put in your own public address. |
| `Game port must be from 1 to 32767...` | Choose a lower Game Port and forward that one. |
| `This settings folder is already used by a running container...` | Two containers have the same Settings Folder. Give each its own. |
| `Could not prepare a private folder under ...` or `Could not use the settings folder ...` | WARHOST cannot write to the Settings Folder. Check the path, and that the share is not read-only. |
| `Eugen's start script was not found at ...` | Update the container. If it still stops, write in the [forum thread](https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/). |

If Unraid cannot pull the image at all, check Repository on the form. It has to be `ghcr.io/matthewariel/warhost:latest`.

### The server does not start

The page stays up and says why.

| Line in the log | What to do |
| --- | --- |
| `This server is stopped, as you left it...` | Press Start on the page. |
| `Game port 10400 is already in use...` | Something else on Unraid has that port. If it needs it only for a moment, wait: WARHOST looks every 30 seconds. Otherwise choose another Game Port and forward that one. |
| `Could not read Version for Workshop item ...` | Steam did not answer, or there is no such mod. Check the internet access and press Start again, or switch the mod off on the page. |
| `The dedicated server ended by itself ...` | Eugen's server stopped or crashed. WARHOST starts it again, up to three times within 10 minutes. Eugen's own lines above it can say more. With `signal 9 (SIGKILL)` the machine may have run out of memory. |
| `Workshop mod list must be empty or Workshop ids...` | The `ModList` line in `variables.ini` cannot be read. It takes ids joined with hyphens, such as `3811913066-3474588989`. |
| `warhost.json in the settings folder could not be read...` | WARHOST no longer knows whether this server was running, so it stays off. Press Start. |

### Nobody can find or join it

| What you see | What to do |
| --- | --- |
| Nobody finds the server, and the log says `Failed to connect to match making server` | Check login and key, that no more than five servers use them, and that Unraid can open connections to the internet. Eugen's service is at `178.32.126.73`, port `10002`. |
| `Eugen login still has the example text...`, or the same about the key | Put in your own from Eugen's reply. |
| `Public WAN IP ... is not the address of an internet connection...` | The field has a name, a port, or `http` in it. Eugen's server does not use that, so players may not get in. Put in only the number. |
| `Public WAN IP ... is an address inside a home network...` | Put in the public address from step 2. |
| Players at home can join, others cannot | Step 2: TCP and UDP both, and a public address that is still right. |
| Others can join, you at home cannot | Your router does not lead your own public address back into your home. Look for NAT loopback or hairpin NAT in its settings. The server itself is fine. |
| `Workshop item ... is pinned at Version ...` | Players with the newer mod are refused. Let the mod follow Steam on the page. |
| Players are told that a mod is missing | They have to subscribe to it and enable it in WARNO's Mod Center. If the mod was updated just now, restart the server. |
| `Map ... is not a Red Dragon scenario...` or `Workshop Mod List is empty and Map ...` | Map and mods do not fit together. Pick the map again on the page, and switch off a mod you do not need. |
| `Eugen's server turns the AI off...` | Only one side has a deck. Change something on the page, such as the server name, and press Save and restart. Any save repairs it. |

### The page does not open

| What you see | What to do |
| --- | --- |
| `This browser is too old for this page...` | Update the browser. The page needs Safari 16.2 (iOS 16.2), Firefox 121, Chrome 111, Edge 111, or a newer one. |
| The browser cannot connect | The log has to say `WebUI listening on ...` with the address. If it says `WebUI is off...`, set **WebUI** to `true`. |
| `WebUI port ... is already in use...` | Another program or container has that port. Choose another WebUI Port. The game server runs without the page. |
| The Docker button opens the page of another server | Edit the container, turn on **Advanced View**, and put this container's WebUI Port into the **WebUI** box. |
| `Set a WebUI password to use this address.` | You opened the page under an outside name. Put a password into **WebUI Password** on the form. If the form has no such field, [add it](#add-the-password-to-an-existing-container). Without a password the page answers only to an IP address or a name of your home network, such as `tower.local`. |
| A server is missing on the page | It needs WARHOST 1.30, host networking, and a WebUI Port from `11400` to `11409`. |
| A server stands there as `Locked` | It has another password or another Eugen key. Sign in on its own page, or give all servers the same password. |

## A mod or map that is not in the lists

The page has no field for an unknown mod, but it keeps one you add in `variables.ini`, in the settings folder.

The maps the page knows are on its **Maps** tab. For any other one:

1. The number in the address of the mod's Workshop page is its id. Subscribe to it in Steam and let it download.
2. On your PC, go to your Steam folder, then `steamapps\workshop\content\1611600\`, and open the folder with that number. Each map in its `Scenarios` folder has four files, such as `RDPort_JungleLaw_2v2_CONQ_Assets.dat`. The part before `_Assets.dat` is the scenario ID. A mod without maps has no such folder.
3. In `variables.ini`, set these lines. More than one mod is joined with hyphens.

   ```ini
   Map = RDPort_JungleLaw_2v2_CONQ
   ModList = 3811913066
   ModTagList = Maps-Scenarios
   CombatRule = 2
   ```

   `CombatRule` is `2` for Conquest and `1` for Destruction. The tags are only what the server browser shows.
4. Restart the server on the page. WARHOST looks up the version of the mod and writes it behind the id.

## Without Community Applications

For the `dev` version, or when the Apps tab is not available. Close **Add Container** first, then open the terminal (`>_` at the top right of Unraid) and paste one of these. They save WARHOST's form on the flash drive.

```sh
mkdir -p /boot/config/plugins/dockerMan/templates-user
curl -fsSL -o /boot/config/plugins/dockerMan/templates-user/my-WARHOST.xml \
  https://raw.githubusercontent.com/matthewariel/WARHOST/main/templates/warhost.xml
```

The `dev` version gets changes before they are released, so expect rough edges:

```sh
mkdir -p /boot/config/plugins/dockerMan/templates-user
curl -fsSL -o /boot/config/plugins/dockerMan/templates-user/my-WARHOST-dev.xml \
  https://raw.githubusercontent.com/matthewariel/WARHOST/dev/templates/warhost.xml
```

Then **Docker**, **Add Container**, and under **Template** pick **WARHOST** or **WARHOST-dev**. Go on with [step 3](#3-install-the-container) at the form.
