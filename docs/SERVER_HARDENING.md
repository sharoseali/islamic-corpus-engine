# Server hardening checklist (shared Hostinger VPS)

Commands are run by the operator on the server (`ssh root@72.61.138.185`)
unless marked PC. Each step is independent; do them in order and check
the result before the next. Nothing here changes the Elaaj containers.

## 1. Keep SSH open for yourself before locking anything

PC: confirm key login works from a second terminal and keep it open while
changing the SSH configuration.

```bash
ssh -o PasswordAuthentication=no root@72.61.138.185 'echo key login ok'
```

## 2. SSH: keys only, no root password

SERVER:

```bash
install -d -m 755 /etc/ssh/sshd_config.d
cat > /etc/ssh/sshd_config.d/90-hardening.conf <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
PubkeyAuthentication yes
MaxAuthTries 4
LoginGraceTime 30
X11Forwarding no
EOF
sshd -t && systemctl reload ssh
```

Then, from the still-open second terminal on the PC, open a new
connection to confirm it works before closing anything.

## 3. fail2ban for SSH

SERVER:

```bash
apt-get update && apt-get install -y fail2ban
cat > /etc/fail2ban/jail.d/sshd.local <<'EOF'
[sshd]
enabled = true
maxretry = 5
findtime = 10m
bantime = 1h
EOF
systemctl enable --now fail2ban
fail2ban-client status sshd
```

## 4. Firewall: only what is served

Check what is open and what listens:

```bash
ufw status numbered
ss -tlnp | grep -v 127.0.0.1
```

Elaaj needs nothing beyond nginx (80, 443) because Caddy binds to
loopback ports (8090, 8453). The other sites' upstreams (5000, 8000) and
PostgreSQL 14 and redis should listen on 127.0.0.1 only. If `ss` shows
any of them on `0.0.0.0` or `*`, that service's own configuration must be
changed to bind to localhost; a firewall rule alone is a second line:

```bash
ufw default deny incoming
ufw default allow outgoing
ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
ufw status verbose
```

Docker publishes ports past ufw. The Elaaj compose file publishes only
`127.0.0.1:8090` and `127.0.0.1:8453`, which is safe. Check that no other
container publishes on all interfaces:

```bash
docker ps --format '{{.Names}}  {{.Ports}}'
```

## 5. Automatic security updates and the pending kernel

```bash
apt-get install -y unattended-upgrades
dpkg-reconfigure -plow unattended-upgrades
apt-get upgrade -y
[ -f /var/run/reboot-required ] && echo "reboot needed"
```

Reboot in a quiet moment; the Elaaj stack (`restart: unless-stopped`)
and nginx come back on their own. Verify afterwards:

```bash
docker compose -f /srv/elaaj/docker-compose.prod.yml ps
curl -s https://tarbiyatgah.in/api/v1/health
```

## 6. HTTPS headers on the nginx site

SERVER, in `/etc/nginx/sites-available/elaaj` inside the `server` block
that listens on 443 (add after the `server_name` line):

```nginx
add_header Strict-Transport-Security "max-age=31536000" always;
add_header X-Content-Type-Options nosniff always;
add_header Referrer-Policy strict-origin-when-cross-origin always;
add_header Permissions-Policy "microphone=(self), camera=(), geolocation=()" always;
```

The microphone permission must stay allowed for voice search. Then:

```bash
nginx -t && systemctl reload nginx
curl -sI https://tarbiyatgah.in/ur | grep -i strict
```

## 7. Secrets

- `/srv/elaaj/.env` holds the database password only; it is readable by
  root only (`chmod 600 /srv/elaaj/.env`).
- The sunnah.com API key is never on the server. Imports run on the PC.
- GitHub deploy key (`/root/.ssh/ebd_deploy_key`) is read-only on the
  repository; the Actions key in `authorized_keys` can be restricted to
  the deploy command if wanted (`command="..."` prefix in authorized_keys).

## 8. Backups

A nightly database dump kept for seven days (the content is also
reproducible from a bundle, so this covers the Ask log and feedback):

```bash
cat > /etc/cron.daily/elaaj-backup <<'EOF'
#!/bin/sh
cd /srv/elaaj || exit 1
mkdir -p /srv/backups
docker compose -f docker-compose.prod.yml exec -T db pg_dump -U ice_admin -d islamic_corpus -Fc > /srv/backups/elaaj-$(date +%F).dump
find /srv/backups -name 'elaaj-*.dump' -mtime +7 -delete
EOF
chmod +x /etc/cron.daily/elaaj-backup && /etc/cron.daily/elaaj-backup && ls -la /srv/backups
```
