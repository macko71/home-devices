NAS_HOST ?= 192.168.2.24
NAS_USER ?= olej
NAS_PATH ?= /volume1/docker/home-devices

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
	@ssh -o BatchMode=yes -o ConnectTimeout=5 $(NAS_USER)@$(NAS_HOST) true \
		|| (echo "✗ SSH failed — ensure key is in ~/.ssh/authorized_keys on NAS" && exit 1)
	@echo "✓ NAS is reachable and SSH works"

deploy: check-nas
	@echo "→ Syncing source to NAS..."
	rsync -avz --delete \
		--exclude='.git' \
		--exclude='__pycache__' \
		--exclude='*.pyc' \
		--exclude='.env' \
		--exclude='venv/' \
		--exclude='.DS_Store' \
		./ $(NAS_USER)@$(NAS_HOST):$(NAS_PATH)/
	@echo "→ Syncing .env..."
	scp .env $(NAS_USER)@$(NAS_HOST):$(NAS_PATH)/.env
	@echo "→ Building and restarting on NAS..."
	ssh $(NAS_USER)@$(NAS_HOST) "cd $(NAS_PATH) && docker compose up --build -d && docker compose ps"
	@echo "→ Waiting for startup..."
	@sleep 5
	@curl -sf http://$(NAS_HOST):8080/health && echo "\n✓ Deploy OK" || echo "\n✗ Health check failed"

# ── Remote management ─────────────────────────────────────────────────────────

logs:
	ssh $(NAS_USER)@$(NAS_HOST) "cd $(NAS_PATH) && docker compose logs -f"

shell:
	docker compose exec homedevices bash

nas-shell:
	ssh $(NAS_USER)@$(NAS_HOST) "cd $(NAS_PATH) && docker compose exec homedevices bash"

nas-stop:
	ssh $(NAS_USER)@$(NAS_HOST) "cd $(NAS_PATH) && docker compose down"

nas-restart:
	ssh $(NAS_USER)@$(NAS_HOST) "cd $(NAS_PATH) && docker compose restart"

# ── Tests ─────────────────────────────────────────────────────────────────────

test:
	cd backend && python -m pytest tests/ -v
