UV ?= uv

.PHONY: setup build build-windows version test run
setup:
	$(UV) sync --locked --group build
	$(UV) run --group build tools/build.py setup
build:
	$(UV) run --locked --group build tools/build.py build
build-windows:
	$(UV) run --locked --group build tools/build.py build-windows $(BUILD_ARGS)
version:
	$(UV) run --locked tools/build.py version
test:
	$(UV) run --locked --group build pytest -q
run:
	$(UV) run --locked python -m backend.desktop
