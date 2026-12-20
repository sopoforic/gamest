.PHONY: dist pypi test cov lint fmt typecheck check reinstall container web dev-deps dev clean-build up down bash

## Testing
test:                ## Run all tests
	hatch run test

cov:                 ## Run tests with coverage report
	hatch run cov

## Linting & Formatting
lint:                ## Run ruff + black check
	hatch run lint:style

fmt:                 ## Auto-format (black + ruff --fix)
	hatch run lint:fmt

typecheck:           ## Run mypy type checking
	hatch run lint:typing

check:               ## Run all lint + type checks (CI-equivalent)
	hatch run lint:all

## Environment
reinstall:           ## Recreate hatch env (picks up new entry points)
	hatch env prune && hatch env create

## Release
dist:                ## Build the sdist and wheel into dist/ (cleans it first)
	hatch build --clean

pypi: dist           ## Upload dist/ to PyPI
	twine upload dist/* --repository gamest

## Docker
container:           ## Build the production image (gamest:latest)
	@(DOCKER_BUILDKIT=1 docker build -t gamest:latest --target final -f Dockerfile .)

web:                 ## Build the experimental web server image (gamest-web:latest)
	@(DOCKER_BUILDKIT=1 docker build -t gamest-web:latest --target web -f Dockerfile .)

dev-deps:            ## Build the dev toolchain image (gamest:dev-deps)
	@(DOCKER_BUILDKIT=1 docker build -t gamest:dev-deps --target dev-deps -f Dockerfile .)

dev:                 ## Build the self-contained dev image (gamest:dev)
	@(DOCKER_BUILDKIT=1 docker build -t gamest:dev --target dev -f Dockerfile .)

clean-build:         ## Rebuild dev images with --pull --no-cache
	@(DOCKER_BUILDKIT=1 docker build --pull --no-cache -t gamest:dev-deps --target dev-deps -f Dockerfile .)
	HOST_UID=$$(id -u) HOST_GID=$$(id -g) docker compose build --no-cache

up: dev-deps         ## Build and start the dev container
	HOST_UID=$$(id -u) HOST_GID=$$(id -g) docker compose up -d --build

down:                ## Stop the dev container
	docker compose down

bash:                ## Open a shell in the dev container
	@docker compose exec app bash

## Help
help:                ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

.DEFAULT_GOAL := help
