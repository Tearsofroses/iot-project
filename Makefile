# Offline checks that need no hardware.
test:
	$(MAKE) -C firmware/sensor_node/test_host
	cd gateway && uv run pytest -q
.PHONY: test
