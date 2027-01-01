# On a server

A laptop sleeps, travels and runs out of battery. A session counts for the
test only if at least 80% of its bars arrived in time, so SubMOA belongs on
a computer that never sleeps.

**Needs:** Debian 12 or newer, or Ubuntu 24.04 or newer, with systemd. One
small virtual machine is enough: SubMOA takes about 60 MB of memory. No
open ports except SSH.

## Install

```bash
curl -fsSLO https://raw.githubusercontent.com/mmlsk/submoa/main/deploy/install.sh
less install.sh          # read it first
sudo bash install.sh
sudo submoa alerts       # phone topic and a test message
sudo submoa check
```

It installs the newest release in `/opt/submoa` and keeps the data in
`/var/lib/submoa`. systemd starts it with the machine and again after a
crash. It runs as its own user, which can write to its data folder and
nowhere else.

The commands are the same as on a Mac, with `sudo`. `submoa connect` works
on a Mac only.

## See the page

The page answers only on the server itself. Reach it through SSH:

```bash
ssh -N -L 8787:127.0.0.1:8787 you@server
```

Then open http://127.0.0.1:8787. Do not open port 8787 to the internet:
the page has no password.

## Move from a Mac

Only one copy may run at a time, or each hides the other's outage.

1. On the Mac: `submoa stop`, then `submoa backup`. It prints the folder.
2. `scp -r FOLDER you@server:submoa-copy`
3. On the server: `sudo COPY=submoa-copy bash install.sh`
4. To keep the phone's subscription, copy the `NTFY_TOPIC` line from
   `live_data/settings.env` on the Mac to `/var/lib/submoa/settings.env`
   and run `sudo submoa restart`.
5. On the Mac: remove the login start, if there is one.

Move outside the session. The ledger continues; nothing is backfilled.

## Update, or go back

```bash
sudo bash install.sh            # newest release
sudo bash install.sh v2.0.0     # a given one
```

The data is not touched. Do it outside the session.

## Backup

A copy on the same disk does not survive the disk. On Google Cloud, give
the server a bucket it can add files to, and nothing more:

```bash
gcloud storage buckets add-iam-policy-binding gs://BUCKET \
  --member=serviceAccount:THE_SERVER_ACCOUNT \
  --role=roles/storage.objectCreator
echo BACKUP_BUCKET=BUCKET | sudo tee -a /var/lib/submoa/settings.env
sudo submoa restart
sudo submoa backup       # sends one now
```

Every copy gets its own folder, named after its New York time. The server
cannot change or delete what it has sent, so a fault on it cannot either.
The bucket keeps every copy, about 0.25 MB each at the start. To restore,
download a folder that has a `manifest.json` and use
`submoa restore FOLDER`.

Elsewhere, point `BACKUP_DIR` in `/var/lib/submoa/settings.env` to storage
outside the server, or bring the copies home yourself:

```bash
ssh you@server 'sudo tar -C /var/lib/submoa -cz backups' > submoa-backups.tgz
```

## If something is wrong

| | |
|---|---|
| What is it doing? | `sudo submoa status` |
| Which channel fails? | `sudo submoa check` |
| Its messages | `sudo journalctl -u submoa -n 50` |
