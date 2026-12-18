build-RideApi:
	mkdir -p "$(ARTIFACTS_DIR)/backend" "$(ARTIFACTS_DIR)/solver"
	cp backend/*.py "$(ARTIFACTS_DIR)/backend/"
	cp solver/*.py "$(ARTIFACTS_DIR)/solver/"
