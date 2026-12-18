.PHONY: help up down logs seed db-reset test lint clean

help:
	@echo "VLE-Tool — Cac lenh van hanh Docker-First:"
	@echo "  make up        Build va khoi chay cac container o che do nen"
	@echo "  make down      Dung va go cac container (giu nguyen du lieu)"
	@echo "  make logs      Xem log realtime cua fastapi va caddy"
	@echo "  make seed      Nap du lieu khoi tao (idempotent)"
	@echo "  make db-reset  Xoa volume Postgres va khoi tao lai tu dau (chi dung dev)"
	@echo "  make test      Chay toan bo bo kiem thu tu dong trong container fastapi"
	@echo "  make lint      Kiem tra cu phap Python va tinh toan ven tai lieu"
	@echo "  make clean     Don sach __pycache__ va tep tam"

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100 fastapi caddy

seed:
	docker compose exec -T -e PYTHONPATH=/app fastapi python scripts/seed.py

db-reset:
	docker compose down -v
	docker compose up -d postgres redis
	docker compose up -d fastapi caddy

test:
	docker compose exec -T worker python -m pytest -v tests/

lint:
	docker compose exec -T worker python -c "import ast, pathlib; [ast.parse(p.read_text(encoding='utf-8'), filename=str(p)) for root in ('backend', 'tests') for p in pathlib.Path(root).rglob('*.py')]; print('Python AST lint OK')"
	docker compose exec -T worker python -m pytest -q tests/docs_test.py

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .ruff_cache htmlcov .coverage
