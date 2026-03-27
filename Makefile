NAS_HOST ?= 192.168.2.24
NAS_USER ?= docker-admin
NAS_PATH ?= /volume1/docker/home-devices
SSH := ssh -o BatchMode=yes -o ConnectTimeout=5
# Synology SSH sessions don't include /usr/local/bin in PATH — prepend it
NAS_ENV := PATH=/usr/local/bin:$$PATH

.PHONY: dev build deploy logs shell test check-nas

# ── Local development ─────────────────────────────────────────────────────────

dev:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build

dev-bg:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build -d

stop:
	docker compose down

# ── Build ─────────────────────────────────────────────────────────────────────

build:
	docker buildx build --platform linux/amd64 -t homedevices:latest ./backend

# ── NAS deployment ────────────────────────────────────────────────────────────

check-nas:
	@echo "→ Checking NAS reachability..."
	@ping -c1 -W1 $(NAS_HOST) > /dev/null || (echo "✗ NAS unreachable at $(NAS_HOST)" && exit 1)
	@echo "→ Checking SSH access..."
	@$(SSH) $(NAS_USER)@$(NAS_HOST) true \
		|| (echo "✗ SSH failed — ensure key is in ~/.ssh/authorized_keys on NAS" && exit 1)
	@echo "✓ NAS is reachable and SSH works"

deploy: check-nas
	@echo "→ Syncing source to NAS..."
	tar czf - \
		--exclude='.git' \
		--exclude='.env' \
		--exclude='.claude' \
		--exclude='__pycache__' \
		--exclude='*.pyc' \
		--exclude='.venv' \
		--exclude='venv' \
		--exclude='.DS_Store' \
		--exclude='data' \
		. | $(SSH) $(NAS_USER)@$(NAS_HOST) "mkdir -p $(NAS_PATH) && cd $(NAS_PATH) && tar xzf - 2>/dev/null"; true
	@echo "→ Syncing .env..."
	cat .env | $(SSH) $(NAS_USER)@$(NAS_HOST) "cat > $(NAS_PATH)/.env"
	@echo ""
	@echo "✓ Files synced. Now run to rebuild the container:"
	@echo "  make docker-up"

# Run this interactively so sudo password prompt works
docker-up:
	ssh -tt $(NAS_USER)@$(NAS_HOST) "$(NAS_ENV) && cd $(NAS_PATH) && sudo docker compose up --build -d && sudo docker compose ps"
	@sleep 5
	@curl -sf http://$(NAS_HOST):8080/health && echo "\n✓ Deploy OK" || echo "\n✗ Health check failed"

# ── Remote management ─────────────────────────────────────────────────────────

logs:
	ssh -tt $(NAS_USER)@$(NAS_HOST) "$(NAS_ENV) && cd $(NAS_PATH) && sudo docker compose logs -f"

shell:
	docker compose exec homedevices bash

nas-shell:
	ssh -tt $(NAS_USER)@$(NAS_HOST) "$(NAS_ENV) && cd $(NAS_PATH) && sudo docker compose exec homedevices bash"

nas-stop:
	ssh -tt $(NAS_USER)@$(NAS_HOST) "$(NAS_ENV) && cd $(NAS_PATH) && sudo docker compose down"

nas-restart:
	ssh -tt $(NAS_USER)@$(NAS_HOST) "$(NAS_ENV) && cd $(NAS_PATH) && sudo docker compose restart"

# ── Tests ─────────────────────────────────────────────────────────────────────

test:
	cd backend && python -m pytest tests/ -v
