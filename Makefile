# The crawler needs its AppArmor profile loaded first (make sandbox-profile). NOSANDBOX=1 = weaker fallback.
# The `public` profile (cloudflared) is on once .env has a tunnel token, so every `make up` keeps the tunnel running.
# With it comes docker-compose.public.yml: the public site and API leave the `edge` network (no route to the home
# network or the internet; :3010 and :8110 stop answering on the LAN). The host itself: `make container-guard`.
PUBLIC ?= $(shell grep -qsE '^CATEGORY_TUNNEL_TOKEN=.+' .env && echo 1)
# The crawler's VPS exit (deployment/vps-exit/) is on once deployment/vps-exit/install.sh has written its settings.
# /etc/cat-egory is root-only, so this is seen under `sudo make ...`; targets that call sudo inside set it themselves.
VPSEXIT ?= $(shell test -e /etc/cat-egory/wg-exit/wg-exit.env && echo 1)
COMPOSE = docker compose -f deployment/docker-compose.yml $(if $(NOSANDBOX),-f deployment/docker-compose.nosandbox.yml) \
	$(if $(PUBLIC),-f deployment/docker-compose.public.yml) $(if $(VPSEXIT),-f deployment/docker-compose.vps-exit.yml) \
	--env-file .env $(if $(PUBLIC),--profile public)
PY ?= .venv/bin/python

.PHONY: env up rebuild down logs ps test test-unit lint migrate seed sandbox-profile selftest backup backup-timer restore-test docker-after-vpn offsite-init offsite-check cve-timer cve-check patch-timer patch-check monitor-watch monitor-check container-guard container-metrics container-metrics-check wg-exit-selftest wg-exit-vps wg-exit-check

env:            ## create .env with random secrets
	./deployment/scripts/generate-env.sh

up:             ## build and start the stack
	$(COMPOSE) up -d --build
	@# the nightly patch (auto_patch.py) rebuilds only from this commit with a clean tree
	-@git -c safe.directory=$(CURDIR) rev-parse HEAD > .deployed-commit
	@# alert rules and the Alertmanager config are bind-mounted files: a changed file does not recreate the container,
	@# so tell both to read them again (Prometheus keeps the old rules if the new ones do not load)
	-$(COMPOSE) kill -s SIGHUP prometheus alertmanager

# `make up` keeps cached layers, so `apk upgrade` / `apt-get upgrade` steps do not run again and package fixes from
# the CVE watch never arrive. This pulls the base images and builds without the cache. SERVICES=postgres limits it.
rebuild:        ## pull base images, build without the cache, restart (SERVICES=... for some)
	$(COMPOSE) build --no-cache --pull $(SERVICES)
	$(COMPOSE) up -d
	-@git -c safe.directory=$(CURDIR) rev-parse HEAD > .deployed-commit

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

test:           ## unit + integration (integration needs CATEGORY_TEST_DATABASE_URL)
	$(PY) -m pytest

test-unit:
	$(PY) -m pytest tests/unit

lint:
	$(PY) -m ruff check .

migrate:
	$(PY) -m alembic upgrade head

seed:
	$(PY) -m database.seed

sandbox-profile: ## install + load the crawler AppArmor profile (needs sudo; survives reboots)
	sudo cp deployment/apparmor/cat-egory-crawler /etc/apparmor.d/
	sudo apparmor_parser -r -W /etc/apparmor.d/cat-egory-crawler

selftest:       ## crawler isolation / sandbox self-test
	$(COMPOSE) exec crawler python -m crawler.selftest

backup:         ## run the nightly backup now, through its systemd unit so it has the same settings (needs sudo)
	@sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/cat-egory-backup.service | cmp -s - /etc/systemd/system/cat-egory-backup.service \
	  || { echo "the installed backup unit is missing or older than deployment/systemd: run make backup-timer first" >&2; exit 1; }
	@echo "-> backing up (this waits until it is done; follow it with: journalctl -fu cat-egory-backup.service)"
	sudo systemctl start cat-egory-backup.service
	@sudo journalctl -u cat-egory-backup.service -n 3 --no-pager -o cat

backup-timer:   ## install the nightly backup timer (needs sudo)
	sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/cat-egory-backup.service | sudo tee /etc/systemd/system/cat-egory-backup.service > /dev/null
	sudo cp deployment/systemd/cat-egory-backup.timer /etc/systemd/system/
	sudo systemctl daemon-reload
	sudo systemctl enable --now cat-egory-backup.timer

cleanup-timer:  ## install the weekly Docker housekeeping, its 80 % disk guard and node-exporter's textfile directory (needs sudo)
	sudo install -d -m 755 /var/lib/node_exporter/textfile
	sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/docker-cleanup.service | sudo tee /etc/systemd/system/docker-cleanup.service > /dev/null
	sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/docker-cleanup-guard.service | sudo tee /etc/systemd/system/docker-cleanup-guard.service > /dev/null
	sudo cp deployment/systemd/docker-cleanup.timer deployment/systemd/docker-cleanup-guard.timer /etc/systemd/system/
	sudo systemctl daemon-reload
	sudo systemctl enable --now docker-cleanup.timer docker-cleanup-guard.timer

docker-after-vpn: ## start Docker after WireGuard, so ports bound to the VPN address can open (needs sudo)
	sudo install -D -m 644 deployment/systemd/docker-after-wireguard.conf /etc/systemd/system/docker.service.d/10-after-wireguard.conf
	sudo systemctl daemon-reload

cve-timer:      ## install the daily CVE watch (Trivy over the stack's images, new findings to Telegram; needs sudo)
	sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/cat-egory-cve-watch.service | sudo tee /etc/systemd/system/cat-egory-cve-watch.service > /dev/null
	sudo cp deployment/systemd/cat-egory-cve-watch.timer /etc/systemd/system/
	sudo systemctl daemon-reload
	sudo systemctl enable --now cat-egory-cve-watch.timer

cve-check:      ## scan now and print what would be sent (sends and remembers nothing; needs sudo)
	sudo python3 deployment/scripts/cve_watch.py --dry-run

patch-timer:    ## install the nightly patch (03:30: rebuild own images with an OS-package fix, health checks, rollback; needs sudo)
	sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/cat-egory-auto-patch.service | sudo tee /etc/systemd/system/cat-egory-auto-patch.service > /dev/null
	sudo cp deployment/systemd/cat-egory-auto-patch.timer /etc/systemd/system/
	sudo systemctl daemon-reload
	sudo systemctl enable --now cat-egory-auto-patch.timer

patch-check:    ## show what the nightly patch would rebuild now (changes nothing; needs sudo)
	sudo python3 deployment/scripts/auto_patch.py --dry-run

monitor-watch:  ## install the monitor watch (every 5 min: start Prometheus/Alertmanager if down, Telegram; needs sudo)
	sed 's#@ROOT@#$(CURDIR)#' deployment/systemd/cat-egory-monitor-watch.service | sudo tee /etc/systemd/system/cat-egory-monitor-watch.service > /dev/null
	sudo cp deployment/systemd/cat-egory-monitor-watch.timer /etc/systemd/system/
	sudo systemctl daemon-reload
	sudo systemctl enable --now cat-egory-monitor-watch.timer

monitor-check:  ## say whether Prometheus and Alertmanager are up (starts, sends and remembers nothing; needs sudo)
	sudo python3 deployment/scripts/monitor_watch.py --check

container-metrics: ## install the per-container metrics service (state, health, restarts, CPU, memory -> Grafana "Containers"; needs sudo)
	sudo install -d -m 755 /var/lib/node_exporter/textfile
	sudo install -D -m 755 deployment/scripts/container_metrics.py /usr/local/lib/cat-egory/container_metrics.py
	sudo install -m 644 deployment/systemd/cat-egory-container-metrics.service /etc/systemd/system/cat-egory-container-metrics.service
	sudo systemctl daemon-reload
	sudo systemctl enable cat-egory-container-metrics.service
	sudo systemctl restart cat-egory-container-metrics.service

container-metrics-check: ## print the container metrics once (needs sudo)
	sudo python3 -I deployment/scripts/container_metrics.py --print

wg-exit-selftest: ## test the crawler's VPS exit end to end in throw-away network namespaces (no VPS, no Docker; needs sudo)
	sudo bash deployment/vps-exit/selftest.sh

wg-exit-vps:    ## set up the exit VPS and connect it: make wg-exit-vps VPS=<ipv4> [VPS_USER=root] [SSH_FROM=<cidr>]
	VPS="$(VPS)" VPS_USER="$(or $(VPS_USER),root)" VPS_PORT="$(or $(VPS_PORT),51820)" SSH_FROM="$(SSH_FROM)" \
		bash deployment/vps-exit/install.sh

wg-exit-check: VPSEXIT = 1
wg-exit-check:  ## show the tunnel and the address the crawler's traffic leaves from (needs sudo)
	sudo $(COMPOSE) exec -T wg-exit wg show wg0 < /dev/null
	@echo "the crawler's traffic leaves from:"
	@sudo $(COMPOSE) exec -T egress-proxy python -c "import urllib.request; print(urllib.request.urlopen('https://api.ipify.org', timeout=15).read().decode())" < /dev/null

container-guard: ## install the container guard (iptables: containers vs host and home network; audit mode first; needs sudo)
	sudo install -m 755 deployment/scripts/container-guard.sh /usr/local/sbin/container-guard.sh
	sudo install -m 644 deployment/systemd/container-guard.service /etc/systemd/system/container-guard.service
	sudo test -e /etc/cat-egory/container-guard.env || sudo install -D -m 644 deployment/systemd/container-guard.env /etc/cat-egory/container-guard.env
	sudo systemctl daemon-reload
	sudo systemctl enable container-guard.service
	sudo systemctl restart container-guard.service

offsite-init:   ## create the encrypted off-site repository (needs /etc/cat-egory/offsite.env)
	sudo ./deployment/scripts/offsite-backup.sh init

offsite-check:  ## list off-site snapshots and read back 5 % of the data
	sudo ./deployment/scripts/offsite-backup.sh snapshots
	sudo ./deployment/scripts/offsite-backup.sh check

restore-test:   ## restore the newest backup into a throwaway database (live stack untouched)
	sudo ./deployment/scripts/restore-test.sh
