.PHONY: check size

# The repository's checks: lint, format and tests.
check:
	uv run ruff check
	uv run ruff format --check
	uv run pytest -q

# Lines that are neither blank nor comments, in the .py and .sql files of each part.
size:
	@for part in src:src tests:tests notebook:notebooks; do \
	  printf '%s %s\n' "$${part%%:*}" \
	    "$$(find "$${part#*:}" -name '*.py' -o -name '*.sql' | xargs -r -d '\n' cat \
	        | grep -cvE '^[[:space:]]*(#|--|$$)')"; \
	done
