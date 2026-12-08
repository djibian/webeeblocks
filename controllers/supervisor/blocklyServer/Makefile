ifeq ($(OS),Windows_NT)
    detected_OS := Windows
else
    detected_OS := $(shell uname)
endif

ifeq ($(detected_OS),Windows)
$(error Historical Windows Blockly 2020 build is archived at f5a6432fc38e7b62d4a29cf33cf6e05be86a1b85; see docs/HISTORIQUE.md)
else ifeq ($(detected_OS),Darwin)
	LIBRARIES=-lpthread
	FLAGS=-std=c++17 -Wall -Wextra -Wpedantic
else
	LIBRARIES=-lpthread
	FLAGS=-std=c++17 -Wall -Wextra -Wpedantic
endif

blocklyServer: blocklyServer.cpp
	g++ $(INCLUDE) $(FLAGS) $^ $(LIBRARIES) -o $@
