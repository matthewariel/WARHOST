# Install WARHOST on Unraid

From nothing to a WARNO server your friends can join. You have WARHOST already? Go to [Upgrading](#upgrading-from-an-older-version). This guide is written for Unraid 7. For any other machine with Docker, see the [README](../README.md#other-docker-hosts).

## 1. Get a login and key from Eugen

Email `eugsupport@eugensystems.com`, name the email address of your EugNet account, and ask for a dedicated-server login and key for WARNO. Eugen does not say how long the answer takes. A dedicated key from another Eugen game works too. One pair runs up to five servers.

You get a **login** and a **key**. The login is not always your email address, so use it exactly as it stands in the reply.

## 2. Prepare your network

1. Give your Unraid server a fixed address in your home network, usually a DHCP reservation in the router.
2. On the router, forward the ports `10400` to `10404` to that address **as both TCP and UDP**. Eugen's server needs both. Each of your servers has one of these ports, so for a single server `10400` is enough. You can forward the others later.
3. Compare the WAN address your router shows with the one at <https://www.whatismyip.com/>, opened on a device in the same network.

If they are different, there is another router or your provider's own network in between (often an address from `100.64.` to `100.127.`), and the forward does not reach you. Forward the ports on the other router too, or ask your provider for a public address.

WARHOST finds out the address by itself, also when it changes.

## 3. Install the container

In the **Apps** tab, search for **WARHOST** and choose **Install**. The form opens with most fields filled in.

| Field | What to enter |
| --- | --- |
| Settings Folder | Keep `/mnt/user/appdata/warno`. |
| Eugen Login, Eugen Dedicated Key | From Eugen's reply. |
| Game Port | Keep `10400`, or the first of the five ports you forwarded. |
| WebUI Port | Keep `11400`. |
| WebUI Password | A password for the page, or empty. [What it does](../README.md#password). |

Then choose **Apply**. What is under **Show more settings** can stay as it is.

On the **Docker** tab, turn on **Autostart** for the container if it should start together with Unraid. Which of your servers then start is up to **Auto start** on the page.

## 4. Set up your first server

On the **Docker** tab, click the container and choose **WebUI**. The first of the five places has an example, a 3v3 on Airport. It is off, and nobody can see it.

1. Choose **Name it**, type the server name, and press the check mark. This is what your friends look for. The pencil beside the name changes it later.
2. Pick a map on the **Maps** tab. If it belongs to a map pack, the pack is switched on with it.
3. Choose **Start**. It says **Save and start** when you have picked another map.
4. Turn on **Auto start** under the map if the server should start with the container, also after an update or a reboot. Without it the server stays off until you press Start.

When the server says `In lobby`, look at `WARNO online` under the map. It has to say `Connected`. If it does not, the page says what to check.

**Nickname** is there too. It is your own name for the server, and only this page shows it. Players never see it.

The container's log (click the container, **Logs**) has the lines of all servers. Each one starts with the game port of its server, such as `[10400]`. [Some lines of Eugen's server look like errors but are normal](../README.md#logs).

## 5. Join it

The server is found by its name (step 4).

1. Start WARNO on a PC in your home network and look for that name in the server browser. If it is there, the login, the key, and the way out to Eugen are fine. Some routers do not let you reach your own public address from inside your home. Then you may not be able to join, or see the server at all, although it works for everybody else.
2. Ask somebody outside your home to join. Only that shows that the port forward and the public address are right.

If the server has mods, everybody has to subscribe to them in the Steam Workshop and enable them in WARNO's Mod Center.

## More servers

Open an empty place on the page and press **Set up**. The new server starts with the settings of the example, and from there it goes like in step 4. The page shows its game port: `10401` for the second place, up to `10404` for the fifth. Forward that one too.

If another program uses one of these ports, its place says so and cannot be set up. The others work.

To change **Game Port** before you have set up a server, stop the container and delete the folder of the old port in the Settings Folder, such as `10400`. It holds only the example, which would keep one of the five places.

## Restarting the container

Every restart of the container stops all five servers and ends the matches on them. That goes for an update, a change on the form, and **Restart** on the Docker tab. Afterwards the servers with **Auto start** come back, and the others stay off.

To restart one server, use the page. It leaves the others alone.

## Add the password to an existing container

Unraid keeps the form a container was made with, so a container from before 1.30 does not show the new field. Add it once:

1. **Docker** tab, click the container, **Edit**.
2. At the bottom choose **Add another Path, Port, Variable, Label or Device**.
3. Config Type: `Variable`. Name: `WebUI Password`. Key: `WEB_PASSWORD`. Value: your password.
4. **Add**, then **Apply**. The container restarts, which stops all its servers.

To open the page to everybody at home again, empty the field.

## Let WARHOST look up the public address

A container from before 1.30 has your public address on its form, and that one counts. To let WARHOST look it up and notice when it changes:

1. Update the container first, because a version before 1.30 does not start without the address: on the **Docker** tab choose **Check for Updates** at the bottom, then **apply update** next to the container.
2. Click the container and choose **Edit**.
3. Turn on **Advanced View** at the top right.
4. Next to **Public WAN IP** choose **Remove**, then **Apply**. The container restarts, which stops all its servers.

For a fixed address again, add the field like [the password](#add-the-password-to-an-existing-container), with the Key `EXPOSEDIP`. [What WARHOST asks for this](../README.md#form-fields).

## Upgrading from an older version

Before 1.30 every server had a container of its own. Now one container runs all five. What you have goes on working after the update, and you move over when you like. Nothing is copied or moved, and names, maps, mods, and pins stay.

### I have one container

1. On the **Docker** tab, update the container when nobody is playing. It restarts once, and your server comes back by itself. That is all, if one server is enough for you. Do this before you change the folder, or your server has to be started by hand once.
2. For all five places, click the container and choose **Edit**.
3. Change **Settings Folder** from `/mnt/user/appdata/warno/10400/settings` to `/mnt/user/appdata/warno`, and **Apply**. With another path, leave off the port and `settings` at its end in the same way.
4. Choose **WebUI**. Your server is there, and beside it four empty places.
5. Forward the other game ports when you use them.

### I have several containers

1. On the **Docker** tab, update every WARHOST container. Let each one that you use start once, because that notes its game port and its **Auto start** in its folder.
2. Pick the container you want to keep, best the one with Game Port `10400`. Click each of the others and choose **Stop**.
3. Click the one you keep and choose **Edit**. Change **Settings Folder** from `/mnt/user/appdata/warno/10400/settings` to `/mnt/user/appdata/warno`. **WebUI** has to be `true`. Then **Apply**.
4. Choose **WebUI**. All your servers are on the page, each with the game port it had. The router needs no change.
5. When they are all there, click each of the stopped containers and choose **Remove**. That removes the container and leaves its settings.

- A server that ran in its container after the update has **Auto start** on. One whose container stayed off has it off.
- If the form has no field **WebUI**, add it like [the password](#add-the-password-to-an-existing-container), with the Key `WEB_UI` and the Value `true`.
- Do not start one of the old containers again while the new one has its folder. If two want the same folder, the second has to wait, and the page says so.
- The plugin CA Cleanup Appdata knows the folders of removed containers and offers them for deletion, such as `/mnt/user/appdata/warno/10401/settings`. Do not delete them there. Your servers use them.
- The page has room for five. If you had more, it names the ones that are left out.

### Folders with other names

WARHOST looks for servers one level below the Settings Folder, in folders named after a game port: `10401/settings/`, or `10401/` with the files right in it. Links are not followed. The page names a server it found and does not use.

If a server's folder is somewhere else, for example `/mnt/user/appdata/warno-pve`, stop both containers and open the terminal (`>_` at the top right of Unraid). Move it to its game port, here `10402`:

```sh
mv -T /mnt/user/appdata/warno-pve /mnt/user/appdata/warno/10402
```

If it says `Directory not empty`, there is a server in `10402` already, and nothing was moved. Afterwards start the container you keep. A folder inside `/mnt/user/appdata/warno` that has another name can keep it, if the server has run once with 1.30 in its old container. It has noted its game port then.

A copy of a server's folder, such as `10400 - Copy`, is not used, and the server it was made from runs on. To make a server of the copy, delete `warhost.json` in it, name the folder after a free game port, such as `10403`, and restart the container. The same goes for a server that has once run with the Game Port of another one: delete its `warhost.json`, and it is itself again. Auto start, nickname, and pins have to be set again then.

### More than one Eugen login

A container writes the login and key of its form into the folders of all its servers. So servers with another login need a container of their own, with a Settings Folder outside the first one. The same goes for more than five servers, which need a second login and key.

On the **Docker** tab choose **Add Container**, pick **WARHOST** under **Template**, and turn on **Advanced View**:

| Field | First container | Second container |
| --- | --- | --- |
| Name | `WARHOST` | `WARHOST2` |
| Settings Folder | `/mnt/user/appdata/warno` | `/mnt/user/appdata/warno2` |
| Eugen Login, Eugen Dedicated Key | the first pair | the second pair |
| Game Port | `10400` | `10410` |
| WebUI Port | `11400` | `11410` |
| WebUI (Advanced View) | `http://[IP]:[PORT:11400]/` | `http://[IP]:[PORT:11410]/` |

Change **Name** first. Apply with the name of a container you already have replaces that container. Servers with the second login that you have already go into the second Settings Folder, as under [Folders with other names](#folders-with-other-names).

### What else is different after 1.22

- The page is new. Every server has Start and Stop, and **Auto start** says whether it comes back after an update or a reboot. A server you had before 1.30 has it on.
- A server restarts by itself for a newer mod when nobody is in. [Pin the mod](../README.md#maps-and-mods) if you do not want that.
- A lobby against AI that was saved on the old page opened without any AI. Change something on the **Match rules** tab, such as the server name, and press **Save and restart**. That repairs it.
- The file `.warhost-status` is no longer in the settings folder. If something of yours reads it, it is now in the container: `/run/warhost/10400/status` for the server with that game port, or `/run/warhost/status` as long as the Settings Folder is that of one server.

A container set to `ghcr.io/suchamoneypit/warhost` finds no update. Change its Repository to `ghcr.io/matthewariel/warhost:latest` and Apply.

## Going back

Edit the container, change **Repository**, and Apply:

| Repository | What you get |
| --- | --- |
| `ghcr.io/matthewariel/warhost:1.22` | The last version before the new page |
| `ghcr.io/matthewariel/warhost:1.30` | WARHOST 1.30, rebuilt when Eugen has a new server |
| `ghcr.io/matthewariel/warhost:1.30-` and a day | One image that never changes. The names are on the [package page](https://github.com/matthewariel/WARHOST/pkgs/container/warhost) |
| `ghcr.io/matthewariel/warhost:latest` | The newest version, with updates |

**For 1.22, change Settings Folder in the same step.** That version runs one server per container:

1. Click the container and choose **Edit**.
2. Set **Settings Folder** to the folder of one server, such as `/mnt/user/appdata/warno/10400/settings`, and **Game Port** to the port of that same server.
3. 1.22 does not look up your public address. Put it into **Public WAN IP** under **Show more settings**. If you have removed the field, [add it again](#let-warhost-look-up-the-public-address). <https://www.whatismyip.com/> shows the address.
4. Set **Repository** to `ghcr.io/matthewariel/warhost:1.22`, and **Apply**.
5. Every further server needs a container of its own again, with its own Name, Settings Folder, Game Port, and WebUI Port.

Without step 2, 1.22 finds no server in the folder and makes a new one with the default name.

Your settings keep working in 1.22, and the page looks old again. That version knows no password, so anybody at home can open the page. It knows no Stop and no Auto start, so its server always runs. It looks for new mod versions only at a start.

Only `:latest` brings you new versions of WARHOST, so set it back later.

## Without the page

With **WebUI** on `false`, under **Show more settings**, nobody can press Start. So the server on the first game port always runs, or the one with the lowest port when there is none on it. The others run when they have **Auto start**. The example never starts.

Set your servers up on the page first, turn on **Auto start** where you want it, and then switch the page off. After that you change a server in its [settings files](../README.md#settings-files), and a restart of the container uses them. Without ever turning the page on, change `ServerName` in `10400/settings/variables.ini` and restart the container. The example is then a server of your own that starts.

## Troubleshooting

The page says most of this itself. In the log, look for these lines. The lines of a server have its game port in front, such as `[10401]`. `...` stands for the rest of the line.

### The container stops at once

| Last line in the log | What to do |
| --- | --- |
| `Set Public WAN IP.` | The container still runs a version before 1.30. On the **Docker** tab choose **Check for Updates** at the bottom, then **apply update** next to the container, and start it. If you went back to 1.22 on purpose, fill in **Public WAN IP** instead, see [Going back](#going-back). |
| `Set your Eugen login.` or `Set your Eugen dedicated key.` | Edit the container and fill in that field. |
| `Game port must be from 1 to 32767...` | Choose a lower Game Port and forward the five ports from there. |
| `Eugen's start script was not found at ...` | Update the container. If it still stops, write in the [forum thread](https://forums.unraid.net/topic/200981-support-warhost-game-server-for-warno/). |

If Unraid cannot pull the image at all, check Repository on the form. It has to be `ghcr.io/matthewariel/warhost:latest`.

### A server does not start

The page stays up and says why. The other servers go on. With **WebUI** on `false`, the container stops when none of its servers can run.

| Line in the log | What to do |
| --- | --- |
| `Auto start is off, so it stays off until you press Start...` | That is why nothing runs after an update or a reboot. Press Start, and turn it on under the map. If the container is off too, turn on **Autostart** on Unraid's Docker tab. |
| `There is a server in ... that is not used, because ...` | See [Folders with other names](#folders-with-other-names). |
| `This settings folder is already used by a running container...` or `Another container runs the server on game port ...` | Two containers have the same folder. One container is enough for all servers: [move over](#i-have-several-containers), or give each its own folder. WARHOST looks every 30 seconds and goes on by itself. |
| `Could not write into the Settings Folder...`, `Could not use the settings folder ...`, or `Could not prepare a private folder under ...` | Check the path, that the share is not read-only, and that the disk has space. |
| `Game port 10400 is already in use...` | Something else on Unraid has that port, perhaps an old WARHOST container. Stop that one. WARHOST looks every 30 seconds and goes on by itself. |
| `WARHOST could not look up the public IP address...` | Check the internet access. WARHOST looks every 30 seconds and goes on by itself. If your network blocks `checkip.amazonaws.com` and `icanhazip.com`, fill in **Public WAN IP** under **Show more settings**. |
| `Could not read Version for Workshop item ...` | Steam did not answer, or there is no such mod. Check the internet access and press Start again, or switch the mod off on the page. |
| `The dedicated server ended by itself ...` | Eugen's server stopped or crashed. WARHOST starts it again. After the third time within 10 minutes it stays off until you press Start. Eugen's own lines above it can say more. With `signal 9 (SIGKILL)` the machine may have run out of memory. |
| `Workshop mod list must be empty or Workshop ids...` | The `ModList` line in `variables.ini` cannot be read. It takes ids joined with hyphens, such as `3811913066-3474588989`. |
| `warhost.json in the settings folder could not be read...` | WARHOST no longer knows whether this server has Auto start, so it stays off. Press Start, and turn on Auto start again. |

### Nobody can find or join it

| What you see | What to do |
| --- | --- |
| Nobody finds the server, and the log says `Failed to connect to match making server` | Check login and key, that no more than five servers use them, and that Unraid can open connections to the internet. Eugen's service is at `178.32.126.73`, port `10002`. |
| `Eugen login still has the example text...`, or the same about the key | Put in your own from Eugen's reply. |
| `Public WAN IP ... is not the address of an internet connection...` | The field has a name, a port, or `http` in it. Eugen's server does not use that, so players may not get in. Put in only the number, or [let WARHOST look it up](#let-warhost-look-up-the-public-address). |
| `Public WAN IP ... is an address inside a home network...` | That is not your public address. [Let WARHOST look it up](#let-warhost-look-up-the-public-address). |
| `The public IP address of your internet connection has changed...` | The server restarts by itself once nobody has been in for 2 minutes. With computer players in the lobby, press **Restart now**. |
| Players at home can join, others cannot | [Step 2](#2-prepare-your-network): TCP and UDP both. Then the address: `warhost.json` in the server's folder has the one WARHOST found under `address`. With a VPN it can be the wrong one. If the form has an address, look whether it is still right. |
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
| `WebUI port ... is already in use...` | Another program or container has that port. Choose another WebUI Port. The servers with Auto start run without the page. |
| The Docker button opens the page of another container | Edit the container, turn on **Advanced View**, and put this container's WebUI Port into the **WebUI** box. |
| `Set a WebUI password to use this address.` | You opened the page under an outside name. Put a password into **WebUI Password** on the form. If the form has no such field, [add it](#add-the-password-to-an-existing-container). Without a password the page answers only to an IP address or a name of your home network, such as `tower.local`. |
| The page shows one server and no empty places | The Settings Folder is that of one server. [Change it](#i-have-one-container) to the folder above. If it is the folder above already, the files of a server lie right in it. Stop the container, make a folder in it with the server's game port as its name, move those files there, and start the container. |
| A server is missing on the page | Its folder has to be inside the Settings Folder and named after its game port, see [Folders with other names](#folders-with-other-names). The page has room for five. |
| `You have more WARHOST containers` | [Move them into one](#i-have-several-containers). |
| A place is closed | The page says why: another container uses that server's folder, two folders claim the same game port, or WARHOST cannot use the folder. It looks again every 30 seconds. |

## A mod or map that is not in the lists

The page has no field for an unknown mod, but it keeps one you add in `variables.ini`, in the folder of the server, such as `/mnt/user/appdata/warno/10400/settings/`.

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
