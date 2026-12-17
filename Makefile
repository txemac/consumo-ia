APP := build/Consumo IA.app
INSTALL_DIR := $(HOME)/Applications

.PHONY: app install run clean

app: ## Build the menu bar app into build/
	@rm -rf "$(APP)"
	@mkdir -p "$(APP)/Contents/MacOS" "$(APP)/Contents/Resources"
	@swiftc -O -o "$(APP)/Contents/MacOS/ConsumoIA" ConsumoIA.swift
	@cp Info.plist "$(APP)/Contents/"
	@cp ai_usage.py panel.html "$(APP)/Contents/Resources/"
	@codesign --force --sign - "$(APP)"
	@echo "Built $(APP)"

install: app ## Copy the app to ~/Applications and open it
	@mkdir -p "$(INSTALL_DIR)"
	@pkill -x ConsumoIA || true
	@rm -rf "$(INSTALL_DIR)/Consumo IA.app"
	@cp -R "$(APP)" "$(INSTALL_DIR)/"
	@open "$(INSTALL_DIR)/Consumo IA.app"
	@echo "Installed in $(INSTALL_DIR)"

run: app ## Build and open the app from build/
	@pkill -x ConsumoIA || true
	@open "$(APP)"

clean: ## Remove build output
	@rm -rf build
