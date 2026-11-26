.PHONY: check size screenshots

# The browser of `make screenshots`, and its headless capture of a page.
CHROMIUM ?= chromium
SHOOT = $(CHROMIUM) --headless=new --hide-scrollbars --virtual-time-budget=20000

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

# The README's images, from the synthetic Claude directory of tests/demo.py, made in a
# temporary directory: the notebook runs on a copy, beside which marimo leaves its cache.
# Needs Chromium, and the network for the front end of marimo's exported page.
screenshots:
	set -e; dir=$$(mktemp -d); trap 'rm -rf "$$dir"' EXIT; trap 'exit 130' INT TERM; \
	uv run python -m tests.demo "$$dir/claude"; \
	run=$$(uv run claude-analytics collect --claude-dir "$$dir/claude" --data-dir "$$dir/data" \
	  --settle 0 --tz UTC --billing-day 15); \
	grep -q '<section><h2>Usage limits</h2>' "$$run/report.html"; \
	sed 's|<main>.*<section><h2>Usage limits</h2>|<main><section><h2>Usage limits</h2>|' \
	  "$$run/report.html" >"$$dir/limits.html"; \
	cp notebooks/explore.py "$$dir/"; \
	TZ=UTC CLAUDE_ANALYTICS_DATA_DIR="$$dir/data" CLAUDE_ANALYTICS_BILLING_DAY=15 \
	  uv run --group notebook marimo export html --no-include-code "$$dir/explore.py" -o "$$dir/notebook.html"; \
	$(SHOOT) --user-data-dir="$$dir/profile" --window-size=1000,1015 \
	  --screenshot="$(CURDIR)/docs/screenshots/report-headline.png" "file://$$run/report.html"; \
	$(SHOOT) --user-data-dir="$$dir/profile" --window-size=1000,1245 \
	  --screenshot="$(CURDIR)/docs/screenshots/report-limits.png" "file://$$dir/limits.html"; \
	$(SHOOT) --user-data-dir="$$dir/profile" --window-size=1100,1000 \
	  --screenshot="$(CURDIR)/docs/screenshots/notebook.png" "file://$$dir/notebook.html"
