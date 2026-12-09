# Copyright 2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

PYTHON_COMPAT=( python3_{12..14} )
PYTHON_REQ_USE="ncurses"

inherit git-r3 python-single-r1

DESCRIPTION="Per-core CPU stability tester and AMD Curve Optimizer tuner"
HOMEPAGE="https://github.com/drake127/zen-tuner"
EGIT_REPO_URI="https://github.com/drake127/zen-tuner.git"

LICENSE="Artistic-2 all-rights-reserved"
SLOT="0"
IUSE="argcomplete test"
REQUIRED_USE="${PYTHON_REQUIRED_USE}"
RESTRICT="bindist mirror strip !test? ( test )"

RDEPEND="
	${PYTHON_DEPS}
	dev-libs/gmp:=
	argcomplete? (
		$(python_gen_cond_dep '
			dev-python/argcomplete[${PYTHON_USEDEP}]
		')
	)
"

BDEPEND="
	test? (
		${PYTHON_DEPS}
		$(python_gen_cond_dep '
			dev-python/pytest[${PYTHON_USEDEP}]
		')
	)
"

DOCS=( CHANGELOG.md README.md )

QA_PREBUILT="
	usr/lib/zen-tuner/contrib/*
"

src_test() {
	"${EPYTHON}" -m pytest -v || die "Tests failed with ${EPYTHON}"
}

src_install() {
	emake DESTDIR="${D}" PREFIX=/usr install
	python_fix_shebang "${ED}/usr/lib/zen-tuner/zen_tuner.py"
	python_optimize "${ED}/usr/lib/zen-tuner"
	einstalldocs
}
