PREFIX ?= /usr
LIBDIR ?= $(PREFIX)/lib/zen-tuner
BINDIR ?= $(PREFIX)/bin
INSTALL_CONTRIB ?= 1

.PHONY: all install test

all:

install:
	install -d "$(DESTDIR)$(LIBDIR)" "$(DESTDIR)$(BINDIR)"
	install -m 0755 zen_tuner.py "$(DESTDIR)$(LIBDIR)/zen_tuner.py"
	install -m 0644 pyproject.toml "$(DESTDIR)$(LIBDIR)/pyproject.toml"
	install -d "$(DESTDIR)$(LIBDIR)/lib" "$(DESTDIR)$(LIBDIR)/runners"
	install -m 0644 lib/*.py "$(DESTDIR)$(LIBDIR)/lib/"
	install -m 0644 runners/*.py "$(DESTDIR)$(LIBDIR)/runners/"
ifeq ($(INSTALL_CONTRIB),1)
	cp -a --no-preserve=ownership contrib "$(DESTDIR)$(LIBDIR)/contrib"
endif
	ln -sfn ../lib/zen-tuner/zen_tuner.py "$(DESTDIR)$(BINDIR)/zen-tuner"

test:
	pytest -v
