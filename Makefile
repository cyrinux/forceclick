CC ?= cc
PYTHON ?= python3
CFLAGS ?= -O2 -g
CFLAGS += -std=c11 -Wall -Wextra -Werror -D_FORTIFY_SOURCE=2 -fstack-protector-strong
PREFIX ?= /usr/local

SRC = src/main.c src/fc_state.c src/haptics.c

all: forceclick

forceclick: $(SRC) src/fc_state.h src/haptics.h
	$(CC) $(CFLAGS) -o $@ $(SRC) $(LDFLAGS)

test_state: tests/test_state.c src/fc_state.c src/fc_state.h
	$(CC) $(CFLAGS) --coverage -o $@ tests/test_state.c src/fc_state.c

check: test_state
	./test_state
	PYTHONPATH=menu PYTHONDONTWRITEBYTECODE=1 $(PYTHON) \
		-m unittest discover -s menu/tests

install: forceclick
	install -Dm755 forceclick $(DESTDIR)$(PREFIX)/bin/forceclick

clean:
	rm -f forceclick test_state *.gcda *.gcno *.gcov

.PHONY: all check install clean
