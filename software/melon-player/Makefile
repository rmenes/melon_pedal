# Melon Player LV2 plugin.  make && make install  (installs into ~/.lv2, where melon-pedald looks)
CFLAGS ?= -O2 -Wall -Wextra -Wno-format-truncation
BUNDLE = melon-player.lv2
LV2DIR ?= $(HOME)/.lv2

all: $(BUNDLE)/melon-player.so

$(BUNDLE)/melon-player.so: melon-player.c
	$(CC) $(CFLAGS) -fPIC -shared -fvisibility=hidden -o $@ $< -lm

test: $(BUNDLE)/melon-player.so tests/test_player.c
	$(CC) $(CFLAGS) -o tests/test_player tests/test_player.c -ldl -lm && ./tests/test_player $(BUNDLE)/melon-player.so

install: all
	mkdir -p $(LV2DIR)/$(BUNDLE)
	cp $(BUNDLE)/manifest.ttl $(BUNDLE)/melon-player.ttl $(BUNDLE)/melon-player.so $(LV2DIR)/$(BUNDLE)/

clean:
	rm -f $(BUNDLE)/melon-player.so tests/test_player
