# Third-party licences

This is the inventory of the lemma-gate appliance 1.1.0, on linux-x64. `appliance/sbom.py` made it from the image itself, together with `sbom.cdx.json`, which has every commit, version and hash. It is an inventory and no legal advice.

## 1. lemma-gate itself

The command `lemma-gate` and all code in this repository except the marked third-party files under `benchmarks/` are under the **MIT licence**, see `LICENSE`. If you install it with pip, you get this code and PyYAML, and nothing else from the lists below.

lemma-gate starts the tools below as separate programs and reads their output. It changes none of them. One of them ends up in a program of its own: Verilator turns the design into C++, and the simulation that the compiler builds from it on your machine holds the runtime library of Verilator and that of the compiler.

## 2. Programs that lemma-gate starts

| Component | Version or commit | Licence | Source |
| --- | --- | --- | --- |
| PyYAML | `6.0.5` | MIT. | pkg:pypi/pyyaml@6.0.5 |
| bitwuzla | `8d1eb01093ae` | MIT. | https://github.com/bitwuzla/bitwuzla |
| python3 | `8b6ee5ba3bd0` | PSF-2.0 AND ISC. | https://github.com/python/cpython |
| ric3 | `02c12ff1407b` | GPL-3.0. | https://github.com/gipsyh/rIC3 |
| sby | `b21f778333ef` | ISC. | https://github.com/YosysHQ/sby |
| verilator | `3b026d6506b7` | LGPL-3.0-only OR Artistic-2.0. Upstream offers both. The suite has the text of the first. | https://github.com/verilator/verilator |
| yosys | `0717fcbab0cc` | ISC. | https://github.com/YosysHQ/yosys |
| yosys-slang-plugin | `14669eadab04` | ISC. | https://github.com/povik/yosys-slang |
| z3 | `76182c7e663d` | MIT. | https://github.com/Z3Prover/z3 |

Built into them:

- yosys: abc (MIT-Modern-Variant), bigint (public domain), boost_regex (BSL-1.0), cxxopts (MIT), dlfcn-win32 (MIT), flex (BSD-2-Clause), fmt (MIT), libfst (BSD-2-Clause AND MIT), json11 (MIT), minisat (MIT), sha1 (public domain), slang (MIT), symfpu (BSD-2-Clause), tomlplusplus (MIT), sv-elab (ISC)
- yosys-slang-plugin: fmt (MIT), slang (MIT)

## 3. In the image, not started by lemma-gate

OSS CAD Suite is one archive with many programs. The image leaves out what belongs to place and route, VHDL and waveform viewers. The rest below is there and is not used by the default configuration. Some of it is under the GPL. Who passes the image on passes these programs on too.

| Component | Version or commit | Licence | Source |
| --- | --- | --- | --- |
| pip | `24.0` | MIT. | pkg:pypi/pip@24.0 |
| aiger | `3fcb54954862` | MIT AND BSD-3-Clause. The second is for bliftoaig only. | https://github.com/arminbiere/aiger |
| amaranth | `90449f1e6d5a` | BSD-2-Clause. | https://github.com/amaranth-lang/amaranth |
| amaranth-boards | `f270d210e36b` | BSD-2-Clause. | https://github.com/amaranth-lang/amaranth-boards |
| apicula | `b3927737520d` | MIT. | https://github.com/YosysHQ/apicula |
| avy | `f2e304405f3a` | MIT-Modern-Variant. | https://bitbucket.org/arieg/extavy |
| boolector | `43dae91c1070` | MIT. | https://github.com/Boolector/boolector |
| btor2tools | `d381aefa4560` | MIT. | https://github.com/Boolector/btor2tools |
| cadical | `e7369b4b04fa` | MIT. | https://github.com/arminbiere/cadical |
| cocotb | `41564633538c` | BSD-3-Clause. | https://github.com/cocotb/cocotb |
| cvc4 | `3dda54ba7e69` | BSD-3-Clause. | https://github.com/CVC4/CVC4.git |
| cvc5 | `77d0bec48a74` | BSD-3-Clause. | https://github.com/cvc5/cvc5 |
| dfu-util | `f9a537c93935` | GPL-2.0. | https://git.code.sf.net/p/dfu-util/dfu-util |
| ecpdap | `cd46f4944356` | MIT. | https://github.com/adamgreig/ecpdap |
| ecpprog | `1931c3e121f6` | ISC. | https://github.com/gregdavill/ecpprog |
| eqy | `d35005d5a794` | ISC. | https://github.com/YosysHQ/eqy |
| fujprog | `cc3ea93f2b8d` | BSD-2-Clause. | https://github.com/kost/fujprog |
| graphviz | `da4c2ec6f24c` | EPL-1.0. | https://gitlab.com/graphviz/graphviz |
| iceprogduino | `91f3b5aff502` | Apache-2.0. | https://github.com/OLIMEX/iCE40HX1K-EVB |
| icestorm | `00da9c3e6cef` | ISC. | https://github.com/YosysHQ/icestorm |
| imctk | `1a73a50fd770` | Apache-2.0 OR MIT. The user can choose. | https://github.com/YosysHQ/imctk |
| iverilog | `72ed42f7448b` | GPL-2.0. | https://github.com/steveicarus/iverilog |
| libftdi | `5c2c58e03ea9` | LGPL-2.0-only AND GPL-2.0-only. The library is under the first. Its C++ wrapper is under the second, with an exception for templates. | git://developer.intra2net.com/libftdi |
| libpoly | `1383809f2aa5` | LGPL-3.0. | https://github.com/SRI-CSL/libpoly |
| libusb | `c6a35c56016e` | LGPL-2.1. | https://github.com/libusb/libusb |
| lingeling | `89a167d0d2ef` | MIT. | https://github.com/arminbiere/lingeling |
| mau | `f83dfaaf79ba` | ISC. | https://github.com/YosysHQ/mau |
| mcy | `5a2cad0cbefc` | ISC. | https://github.com/YosysHQ/mcy |
| migen | `e19524c963a8` | BSD-2-Clause. | https://github.com/m-labs/migen |
| openfpgaloader | `65b656e4f0b3` | Apache-2.0. | https://github.com/trabucayre/openFPGALoader |
| openocd | `b6ee13720688` | GPL-2.0-or-later. | https://github.com/openocd-org/openocd |
| picosat | `2c4d88d95db4` | MIT. | https://github.com/mmicko/picosat |
| pono | `b243cef7ea0c` | BSD-3-Clause. | https://github.com/upscale-project/pono |
| prjpeppercorn | `2531c1596392` | ISC. | https://github.com/YosysHQ/prjpeppercorn |
| sby-gui | `e3fddcdf16c5` | ISC. | https://github.com/YosysHQ/sby-gui |
| scy | `d06fad84fdfe` | ISC. | https://github.com/YosysHQ/scy |
| smt-switch | `f2d7d3d6dfcc` | BSD-3-Clause. | https://github.com/makaimann/smt-switch |
| suprove | `723258eca892` | MIT. | https://github.com/super-prove-py3/super-prove-build |
| surfer | `57febdd7ce6d` | EUPL-1.2. | https://gitlab.com/surfer-project/surfer |
| symfpu | `8fbe139bf007` | BSD-2-Clause. | https://github.com/martin-cs/symfpu |
| xdot | `6248c81c21a0` | LGPL-3.0. | https://github.com/jrfonseca/xdot.py |
| yices | `4453f0b269e3` | BSD-3-Clause. | https://github.com/SRI-CSL/yices2 |
| Apycula | `0.37.dev16+g` | MIT. | pkg:pypi/apycula@0.37.dev16+gb39277375 |
| Flask | `2.1.2` | BSD License. | pkg:pypi/flask@2.1.2 |
| Jinja2 | `3.1.6` | BSD License. | pkg:pypi/jinja2@3.1.6 |
| MarkupSafe | `3.0.3` | BSD-3-Clause. | pkg:pypi/markupsafe@3.0.3 |
| MarkupSafe | `3.0.4` | BSD-3-Clause. | pkg:pypi/markupsafe@3.0.4 |
| Pygments | `2.20.0` | BSD-2-Clause. | pkg:pypi/pygments@2.20.0 |
| Werkzeug | `2.3.7` | BSD License. | pkg:pypi/werkzeug@2.3.7 |
| Werkzeug | `3.1.9` | BSD-3-Clause. | pkg:pypi/werkzeug@3.1.9 |
| amaranth | `0.5.10` | BSD-2-clause. | pkg:pypi/amaranth@0.5.10 |
| amaranth | `0.6.0.dev140` | BSD-2-clause. | pkg:pypi/amaranth@0.6.0.dev140 |
| amaranth-boards | `0.0.21` | Copyright (C) 2019-2023 Amaranth HDL contributors. | pkg:pypi/amaranth-boards@0.0.21 |
| attrs | `26.1.0` | MIT. | pkg:pypi/attrs@26.1.0 |
| cattrs | `26.2.1` | MIT. | pkg:pypi/cattrs@26.2.1 |
| click | `8.5.1` | BSD-3-Clause. | pkg:pypi/click@8.5.1 |
| colorama | `0.4.6` | BSD License. | pkg:pypi/colorama@0.4.6 |
| iniconfig | `2.3.0` | MIT. | pkg:pypi/iniconfig@2.3.0 |
| itsdangerous | `2.2.0` | BSD License. | pkg:pypi/itsdangerous@2.2.0 |
| jschon | `0.11.1` | MIT. | pkg:pypi/jschon@0.11.1 |
| migen | `0.9.2` | BSD License. | pkg:pypi/migen@0.9.2 |
| msgpack | `1.2.4` | Apache-2.0. | pkg:pypi/msgpack@1.2.4 |
| packaging | `26.2` | Apache-2.0 OR BSD-2-Clause. | pkg:pypi/packaging@26.2 |
| pip | `23.2.1` | MIT. | pkg:pypi/pip@23.2.1 |
| pluggy | `1.6.0` | MIT. | pkg:pypi/pluggy@1.6.0 |
| pycairo | `1.25.1` | GNU Lesser General Public License v2 (LGPLv2), Mozilla Public License 1.1 (MPL 1.1). | pkg:pypi/pycairo@1.25.1 |
| pytest | `9.1.1` | MIT. | pkg:pypi/pytest@9.1.1 |
| pyvcd | `0.4.2` | MIT. | pkg:pypi/pyvcd@0.4.2 |
| rfc3986 | `2.0.0` | Apache Software License. | pkg:pypi/rfc3986@2.0.0 |
| scy | `0.0.1` | not named. | pkg:pypi/scy@0.0.1 |
| setuptools | `65.5.0` | MIT. | pkg:pypi/setuptools@65.5.0 |
| typing_extensions | `4.16.0` | PSF-2.0. | pkg:pypi/typing-extensions@4.16.0 |
| xdot | `1.1` | GNU Lesser General Public License v3 or later (LGPLv3+). | pkg:pypi/xdot@1.1 |

The suite also has 250 shared libraries without a licence file. `sbom.cdx.json` lists each with its SHA-256 and says that its licence is not named.

## 4. Ubuntu packages

The base image is `ubuntu:24.04@sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09`. The names are those of the copyright file that each package has in `/usr/share/doc`. Their versions are not pinned by the Dockerfile, so an image that you build yourself can have newer ones.

| Package | Version | Licences in its copyright file |
| --- | --- | --- |
| apt | 2.8.4ubuntu0.1 | BSD-3-clause, Expat, GPL-2, GPL-2+ |
| base-files | 13ubuntu10.5 | see /usr/share/doc/base-files/copyright |
| base-passwd | 3.6.3build1 | GPL-2, public-domain |
| bash | 5.2.21-2ubuntu4 | BSD-4-clause-UC, BSD-4-clause-UC and MIT-like, GFDL-NIV-1.3, GPL-2+, GPL-3+, GPL-3+ with Bison exception, Latex2e, MIT-like, permissive |
| binutils | 2.42-4ubuntu2.12 | see /usr/share/doc/binutils/copyright |
| binutils-common | 2.42-4ubuntu2.12 | see /usr/share/doc/binutils-common/copyright |
| binutils-x86-64-linux-gnu | 2.42-4ubuntu2.12 | see /usr/share/doc/binutils-x86-64-linux-gnu/copyright |
| bsdutils | 1:2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| ca-certificates | 20261130ubuntu0.24.04.1 | GPL-2+, MPL-2.0 |
| coreutils | 9.4-3ubuntu6.3 | BSD-4-clause-UC, FSFULLR, GFDL-NIV-1.3, GPL-3+, GPL-3+ and BSD-4-clause-UC, GPL-3+ and ISC, ISC |
| cpp | 4:13.2.0-7ubuntu1 | see /usr/share/doc/cpp/copyright |
| cpp-13 | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/cpp-13/copyright |
| cpp-13-x86-64-linux-gnu | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/cpp-13-x86-64-linux-gnu/copyright |
| cpp-x86-64-linux-gnu | 4:13.2.0-7ubuntu1 | see /usr/share/doc/cpp-x86-64-linux-gnu/copyright |
| curl | 8.5.0-2ubuntu10.18 | BSD-3-Clause, BSD-3-clause, BSD-4-Clause-UC, FSFULLR, GPL-2+ with Autoconf-data exception, GPL-2+ with Libtool exception, GPL-3+ with Autoconf-data exception, … |
| dash | 0.5.12-6ubuntu5 | BSD-3-Clause, BSD-3-clause, GPL-2+, public-domain |
| debconf | 1.5.86ubuntu1 | BSD-2-clause |
| debianutils | 5.17build1 | GPL-2+, SMAIL-GPL, public-domain |
| diffutils | 1:3.10-1ubuntu0.1 | FSFAP, FSFULLR, GFDL-NIV-1.3, GPL-2+, GPL-3+, GPL-3+ and FSFULLR, GPL-3+ with autoconf exception, GPL-3+ with texinfo exception, LGPL-2.0+, LGPL-2.1+, LGPL-3.0… |
| dpkg | 1.22.6ubuntu6.6 | GPL-2+, public-domain-s-s-d |
| e2fsprogs | 1.47.0-2.4~exp1ubuntu4.1 | Apache-2, BSD-3-Clause, GPL or MIT-US-export, GPL-2, GPL-2+ with Texinfo exception, ISC, Kazlib, LGPL-2, Latex2e |
| findutils | 4.9.0-5build1 | BSD-3-clause, BSD-3-clause and/or GPL-3+, FSFAP, FSFULLR, GFDL-NIV-1.3+, GPL with automake exception, GPL-2+, GPL-2+ with Autoconf-data exception, GPL-3+, GPL-… |
| g++ | 4:13.2.0-7ubuntu1 | see /usr/share/doc/g++/copyright |
| g++-13 | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/g++-13/copyright |
| g++-13-x86-64-linux-gnu | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/g++-13-x86-64-linux-gnu/copyright |
| g++-x86-64-linux-gnu | 4:13.2.0-7ubuntu1 | see /usr/share/doc/g++-x86-64-linux-gnu/copyright |
| gcc | 4:13.2.0-7ubuntu1 | see /usr/share/doc/gcc/copyright |
| gcc-13 | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/gcc-13/copyright |
| gcc-13-base | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/gcc-13-base/copyright |
| gcc-13-x86-64-linux-gnu | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/gcc-13-x86-64-linux-gnu/copyright |
| gcc-14-base | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/gcc-14-base/copyright |
| gcc-x86-64-linux-gnu | 4:13.2.0-7ubuntu1 | see /usr/share/doc/gcc-x86-64-linux-gnu/copyright |
| git | 1:2.43.0-1ubuntu7.5 | Apache-2.0, BSD-3-clause, Boost, EDL-1.0, Expat, GPL-1+ or Artistic-1, GPL-2, GPL-2+, ISC, LGPL-2+, LGPL-2.1+, Zlib, dlmalloc, mingw-runtime |
| git-man | 1:2.43.0-1ubuntu7.5 | Apache-2.0, BSD-3-clause, Boost, EDL-1.0, Expat, GPL-1+ or Artistic-1, GPL-2, GPL-2+, ISC, LGPL-2+, LGPL-2.1+, Zlib, dlmalloc, mingw-runtime |
| gpgv | 2.4.4-2ubuntu17.7 | BSD-3-clause, CC0-1.0, Expat, GPL-2+, GPL-3+, GPL-3+ or BSD-3-clause, LGPL-2.1+, LGPL-3+, LGPL-3+ or GPL-2+, RFC-Reference, TinySCHEME, permissive |
| grep | 3.11-4build1 | GPL-3+ |
| gzip | 1.12-1ubuntu3.2 | FSF-manpages, GFDL-1.3+-no-invariant, GPL-3+ |
| hostname | 3.23+nmu2ubuntu2 | GPL-2 |
| init-system-helpers | 1.66ubuntu1 | BSD-3-clause, GPL-2+ |
| libacl1 | 2.3.2-1build1.1 | GPL-2+, LGPL-2+ |
| libapt-pkg6.0t64 | 2.8.4ubuntu0.1 | BSD-3-clause, Expat, GPL-2, GPL-2+ |
| libasan8 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libasan8/copyright |
| libassuan0 | 2.5.6-1build1 | GAP, GAP~FSF, GPL-2+, GPL-2+ with libtool exception, GPL-3+, LGPL-2.1+, LGPL-3+ |
| libatomic1 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libatomic1/copyright |
| libattr1 | 1:2.5.2-1ubuntu0.1 | GPL-2+, LGPL-2+ |
| libaudit-common | 1:3.1.2-2.1ubuntu0.1 | GPL-2, LGPL-2.1 |
| libaudit1 | 1:3.1.2-2.1ubuntu0.1 | GPL-2, LGPL-2.1 |
| libbinutils | 2.42-4ubuntu2.12 | see /usr/share/doc/libbinutils/copyright |
| libblkid1 | 2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| libbrotli1 | 1.1.0-2ubuntu0.1 | MIT |
| libbz2-1.0 | 1.0.8-5.1ubuntu0.1 | BSD-variant, GPL-2 |
| libc-bin | 2.39-0ubuntu8.14 | see /usr/share/doc/libc-bin/copyright |
| libc-dev-bin | 2.39-0ubuntu8.14 | see /usr/share/doc/libc-dev-bin/copyright |
| libc6 | 2.39-0ubuntu8.14 | see /usr/share/doc/libc6/copyright |
| libc6-dev | 2.39-0ubuntu8.14 | see /usr/share/doc/libc6-dev/copyright |
| libcap-ng0 | 0.8.4-2build2 | GPL-2+, GPL-3, LGPL-2.1+ |
| libcap2 | 1:2.66-5ubuntu2.4 | BSD-3-clause, BSD-3-clause or GPL-2, BSD-3-clause or GPL-2+, GPL-2, GPL-2+ |
| libcc1-0 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libcc1-0/copyright |
| libcom-err2 | 1.47.0-2.4~exp1ubuntu4.1 | Apache-2, BSD-3-Clause, GPL or MIT-US-export, GPL-2, GPL-2+ with Texinfo exception, ISC, Kazlib, LGPL-2, Latex2e |
| libcrypt-dev | 1:4.4.36-4build1 | see /usr/share/doc/libcrypt-dev/copyright |
| libcrypt1 | 1:4.4.36-4build1 | see /usr/share/doc/libcrypt1/copyright |
| libctf-nobfd0 | 2.42-4ubuntu2.12 | see /usr/share/doc/libctf-nobfd0/copyright |
| libctf0 | 2.42-4ubuntu2.12 | see /usr/share/doc/libctf0/copyright |
| libcurl3t64-gnutls | 8.5.0-2ubuntu10.18 | BSD-3-Clause, BSD-3-clause, BSD-4-Clause-UC, FSFULLR, GPL-2+ with Autoconf-data exception, GPL-2+ with Libtool exception, GPL-3+ with Autoconf-data exception, … |
| libcurl4t64 | 8.5.0-2ubuntu10.18 | BSD-3-Clause, BSD-3-clause, BSD-4-Clause-UC, FSFULLR, GPL-2+ with Autoconf-data exception, GPL-2+ with Libtool exception, GPL-3+ with Autoconf-data exception, … |
| libdb5.3t64 | 5.3.28+dfsg2-7 | Artistic or BSD-3-clause, BSD-3-clause, BSD-3-clause-fjord, GPL, GPL or Artistic, GPL-3, MIT-old, Ms-PL, Sleepycat, Sleepycat and BSD-3-clause, TCL-like, X11, … |
| libdebconfclient0 | 0.271ubuntu3 | BSD-2-Clause, BSD-2-clause, GPL-2+ |
| liberror-perl | 0.17029-2ubuntu0.1 | Artistic, Artistic or GPL-1+, GPL-1+, MIT/X11 |
| libexpat1 | 2.6.1-2ubuntu0.10 | MIT |
| libext2fs2t64 | 1.47.0-2.4~exp1ubuntu4.1 | Apache-2, BSD-3-Clause, GPL or MIT-US-export, GPL-2, GPL-2+ with Texinfo exception, ISC, Kazlib, LGPL-2, Latex2e |
| libffi8 | 3.4.6-1build1 | Expat, GPL, GPL-2+, GPL-3+, MPL-1.1 or GPL-2+ or LGPL-2.1+, X11, public-domain |
| libgcc-13-dev | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/libgcc-13-dev/copyright |
| libgcc-s1 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libgcc-s1/copyright |
| libgcrypt20 | 1.10.3-2ubuntu0.2 | see /usr/share/doc/libgcrypt20/copyright |
| libgdbm-compat4t64 | 1.23-5.1build1 | GFDL-NIV-1.3+, GPL-2+, GPL-3+ |
| libgdbm6t64 | 1.23-5.1build1 | GFDL-NIV-1.3+, GPL-2+, GPL-3+ |
| libgmp10 | 2:6.3.0+dfsg-2ubuntu6.1 | GPL-2+, GPL-2+ or LGPL-3+, GPL-3+, GPL-3+ with Bison exception, LGPL-3+ |
| libgnutls30t64 | 3.8.3-1.1ubuntu3.6 | see /usr/share/doc/libgnutls30t64/copyright |
| libgomp1 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libgomp1/copyright |
| libgpg-error0 | 1.47-3build2.1 | BSD-3-clause, GPL-3+, LGPL-2.1+, LGPL-2.1+ or BSD-3-clause, g10-permissive |
| libgprofng0 | 2.42-4ubuntu2.12 | see /usr/share/doc/libgprofng0/copyright |
| libgssapi-krb5-2 | 1.20.1-6ubuntu2.13 | see /usr/share/doc/libgssapi-krb5-2/copyright |
| libhogweed6t64 | 3.9.1-2.2build1.1 | Expat, GAP, GPL-2, GPL-2+, GPL-3+ with Autoconf exception, LGPL-2+, LGPL-3+, LGPL-3+ or GPL-2+, public-domain |
| libhwasan0 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libhwasan0/copyright |
| libidn2-0 | 2.3.7-2build1.1 | GPL-2+, GPL-3+, LGPL-3+, LGPL-3+ or GPL-2+, Unicode |
| libisl23 | 0.26-3build1.1 | BSD-2-clause, LGPL-2.1+, MIT |
| libitm1 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libitm1/copyright |
| libjansson4 | 2.14-2build2 | Expat |
| libk5crypto3 | 1.20.1-6ubuntu2.13 | see /usr/share/doc/libk5crypto3/copyright |
| libkeyutils1 | 1.6.3-3build1 | GPL-2+, LGPL-2+ |
| libkrb5-3 | 1.20.1-6ubuntu2.13 | see /usr/share/doc/libkrb5-3/copyright |
| libkrb5support0 | 1.20.1-6ubuntu2.13 | see /usr/share/doc/libkrb5support0/copyright |
| libldap2 | 2.6.10+dfsg-0ubuntu0.24.04.1 | BSD-3-clause, BSD-3-clause-California, BSD-3-clause-variant, BSD-4-clause-California, Beerware, Expat, Expat-ISC, Expat-UNM, F5, FSF-unlimited, FSF-unlimited a… |
| liblsan0 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/liblsan0/copyright |
| liblz4-1 | 1.9.4-1build1.1 | BSD-2-clause, GPL-2+, GPL-2+ or BSD-2-clause |
| liblzma5 | 5.6.1+really5.4.5-1ubuntu0.4 | Autoconf, GPL-2, GPL-2+, LGPL-2.1+, PD, PD-debian, config-h, noderivs, none, permissive-fsf, permissive-nowarranty, probably-PD |
| libmd0 | 1.1.0-2build1.1 | BSD-2-clause, BSD-2-clause-NetBSD, BSD-3-clause, BSD-3-clause-Aaron-D-Gifford, Beerware, ISC, public-domain-md4, public-domain-md5, public-domain-sha1 |
| libmount1 | 2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| libmpc3 | 1.3.1-1build1.1 | see /usr/share/doc/libmpc3/copyright |
| libmpfr6 | 4.2.1-1build1.1 | see /usr/share/doc/libmpfr6/copyright |
| libncursesw6 | 6.4+20240113-1ubuntu2.2 | BSD-3-clause, MIT/X11, X11 |
| libnettle8t64 | 3.9.1-2.2build1.1 | Expat, GAP, GPL-2, GPL-2+, GPL-3+ with Autoconf exception, LGPL-2+, LGPL-3+, LGPL-3+ or GPL-2+, public-domain |
| libnghttp2-14 | 1.59.0-1ubuntu0.5 | BSD-2-clause, Expat, GPL-3+ with autoconf exception, MIT, all-permissive |
| libnpth0t64 | 1.6-3.1build1 | LGPL-2.1+ |
| libp11-kit0 | 0.25.3-4ubuntu2.2 | Apache-2.0, BSD-3-clause, FSFAP, FSFULLR, GPL-2+ with Autoconf-data exception, GPL-3+ with Autoconf-data exception, ISC, LGPL-2.1+, X11, customFSFUL, customFSF… |
| libpam-modules | 1.5.3-5ubuntu5.7 | BSD-3-clause or GPL, BSD-tcp_wrappers, Beerware, GPL-2, GPL-2+, GPL-3, GPL-3+ with Bison exception, LGPL-2+, public-domain |
| libpam-modules-bin | 1.5.3-5ubuntu5.7 | BSD-3-clause or GPL, BSD-tcp_wrappers, Beerware, GPL-2, GPL-2+, GPL-3, GPL-3+ with Bison exception, LGPL-2+, public-domain |
| libpam-runtime | 1.5.3-5ubuntu5.7 | BSD-3-clause or GPL, BSD-tcp_wrappers, Beerware, GPL-2, GPL-2+, GPL-3, GPL-3+ with Bison exception, LGPL-2+, public-domain |
| libpam0g | 1.5.3-5ubuntu5.7 | BSD-3-clause or GPL, BSD-tcp_wrappers, Beerware, GPL-2, GPL-2+, GPL-3, GPL-3+ with Bison exception, LGPL-2+, public-domain |
| libpcre2-8-0 | 10.42-4ubuntu2.2 | BSD-2-clause, BSD-3-clause, BSD-3-clause-Cambridge with BINARY LIBRARY-LIKE PACKAGES exception, X11, public-domain |
| libperl5.38t64 | 5.38.2-3.2ubuntu0.9 | Artistic, Artistic or GPL-1+ or Artistic-dist, Artistic-2, Artistic-dist, BSD-3-clause, BSD-3-clause-GENERIC, BSD-3-clause-with-weird-numbering, BSD-4-clause-P… |
| libproc2-0 | 2:4.0.4-4ubuntu3.3 | GPL-2.0+, LGPL-2.0+, LGPL-2.1+ |
| libpsl5t64 | 0.21.2-1.1build1 | Chromium, MIT, gnulib |
| libpython3-stdlib | 3.12.3-0ubuntu2.1 | see /usr/share/doc/libpython3-stdlib/copyright |
| libpython3.12-minimal | 3.12.3-1ubuntu0.19 | see /usr/share/doc/libpython3.12-minimal/copyright |
| libpython3.12-stdlib | 3.12.3-1ubuntu0.19 | see /usr/share/doc/libpython3.12-stdlib/copyright |
| libquadmath0 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libquadmath0/copyright |
| libreadline8t64 | 8.2-4build1 | GFDL-NIV-1.3+, GPL-2+, GPL-3, GPL-3+, ISC-no-attribution |
| librtmp1 | 2.4+20151223.gitfa8646d.1-2build7 | see /usr/share/doc/librtmp1/copyright |
| libsasl2-2 | 2.1.28+dfsg1-5ubuntu3.2 | BSD-2-clause, BSD-2-clause and MIT-CMU, BSD-2.2-clause, BSD-3-Clause-Attribution, BSD-3-Clause-Attribution and IBM-as-is, BSD-3-Clause-Attribution and MIT-Expo… |
| libsasl2-modules-db | 2.1.28+dfsg1-5ubuntu3.2 | BSD-2-clause, BSD-2-clause and MIT-CMU, BSD-2.2-clause, BSD-3-Clause-Attribution, BSD-3-Clause-Attribution and IBM-as-is, BSD-3-Clause-Attribution and MIT-Expo… |
| libseccomp2 | 2.5.5-1ubuntu3.1 | LGPL-2.1 |
| libselinux1 | 3.5-2ubuntu2.1 | GPL-2, public-domain |
| libsemanage-common | 3.5-1build5 | GPL-2, LGPL-2.1+ |
| libsemanage2 | 3.5-1build5 | GPL-2, LGPL-2.1+ |
| libsepol2 | 3.5-2build1 | GPL-2, GPL-2+, LGPL-2.1+, Zlib |
| libsframe1 | 2.42-4ubuntu2.12 | see /usr/share/doc/libsframe1/copyright |
| libsmartcols1 | 2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| libsqlite3-0 | 3.45.1-1ubuntu2.12 | GPL-2+, public-domain |
| libss2 | 1.47.0-2.4~exp1ubuntu4.1 | Apache-2, BSD-3-Clause, GPL or MIT-US-export, GPL-2, GPL-2+ with Texinfo exception, ISC, Kazlib, LGPL-2, Latex2e |
| libssh-4 | 0.10.6-2ubuntu0.6 | BSD-2-clause, BSD-3-clause, LGPL-2.1, LGPL-2.1+~OpenSSL, LGPL-2.1+~OpenSSL or BSD-2-clause or BSD-3-clause, public-domain |
| libssl3t64 | 3.0.13-0ubuntu3.18 | Apache-2.0, Artistic, Artistic or GPL-1+, GPL-1+ |
| libstdc++-13-dev | 13.3.0-6ubuntu2~24.04.2 | see /usr/share/doc/libstdc++-13-dev/copyright |
| libstdc++6 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libstdc++6/copyright |
| libsystemd0 | 255.4-1ubuntu8.19 | CC0-1.0, Expat, GPL-2 with Linux-syscall-note exception, GPL-2+, LGPL-2.1+, public-domain |
| libtasn1-6 | 4.19.0-3ubuntu0.24.04.2 | see /usr/share/doc/libtasn1-6/copyright |
| libtinfo6 | 6.4+20240113-1ubuntu2.2 | BSD-3-clause, MIT/X11, X11 |
| libtsan2 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libtsan2/copyright |
| libubsan1 | 14.2.0-4ubuntu2~24.04.2 | see /usr/share/doc/libubsan1/copyright |
| libudev1 | 255.4-1ubuntu8.19 | CC0-1.0, Expat, GPL-2 with Linux-syscall-note exception, GPL-2+, LGPL-2.1+, public-domain |
| libunistring5 | 1.1-2build1.1 | FreeSoftware, GFDL-NIV-1.2+, GPL-2+, GPL-2+ with distribution exception, GPL-2+ with distribution exception, Expat and GPL-2+, GPL-3+, GPL-3+ or GFDL-NIV-1.2+,… |
| libuuid1 | 2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| libxxhash0 | 0.8.2-2build1 | BSD-2-clause, BSD-2-clause or GPL-2+, GPL-2+ |
| libzstd1 | 1.5.5+dfsg2-2ubuntu0.1 | BSD-3-clause, BSD-3-clause or GPL-2, Expat, GPL-2, zlib |
| linux-libc-dev | 6.8.0-163.163 | see /usr/share/doc/linux-libc-dev/copyright |
| login | 1:4.13+dfsg1-4ubuntu3.2 | BSD-3-clause, GPL-1, GPL-2+, public-domain |
| logsave | 1.47.0-2.4~exp1ubuntu4.1 | Apache-2, BSD-3-Clause, GPL or MIT-US-export, GPL-2, GPL-2+ with Texinfo exception, ISC, Kazlib, LGPL-2, Latex2e |
| make | 4.3-4.1build2 | GPL-3+ |
| mawk | 1.3.4.20240123-1build1 | CC-BY-3.0, GPL-2.0-only, X11 |
| media-types | 10.1.0 | ad-hoc |
| mount | 2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| ncurses-base | 6.4+20240113-1ubuntu2.2 | BSD-3-clause, MIT/X11, X11 |
| ncurses-bin | 6.4+20240113-1ubuntu2.2 | BSD-3-clause, MIT/X11, X11 |
| netbase | 6.4 | GPL-2 |
| openssl | 3.0.13-0ubuntu3.18 | Apache-2.0, Artistic, Artistic or GPL-1+, GPL-1+ |
| passwd | 1:4.13+dfsg1-4ubuntu3.2 | BSD-3-clause, GPL-1, GPL-2+, public-domain |
| perl | 5.38.2-3.2ubuntu0.9 | Artistic, Artistic or GPL-1+ or Artistic-dist, Artistic-2, Artistic-dist, BSD-3-clause, BSD-3-clause-GENERIC, BSD-3-clause-with-weird-numbering, BSD-4-clause-P… |
| perl-base | 5.38.2-3.2ubuntu0.9 | Artistic, Artistic or GPL-1+ or Artistic-dist, Artistic-2, Artistic-dist, BSD-3-clause, BSD-3-clause-GENERIC, BSD-3-clause-with-weird-numbering, BSD-4-clause-P… |
| perl-modules-5.38 | 5.38.2-3.2ubuntu0.9 | Artistic, Artistic or GPL-1+ or Artistic-dist, Artistic-2, Artistic-dist, BSD-3-clause, BSD-3-clause-GENERIC, BSD-3-clause-with-weird-numbering, BSD-4-clause-P… |
| procps | 2:4.0.4-4ubuntu3.3 | GPL-2.0+, LGPL-2.0+, LGPL-2.1+ |
| python3 | 3.12.3-0ubuntu2.1 | see /usr/share/doc/python3/copyright |
| python3-minimal | 3.12.3-0ubuntu2.1 | see /usr/share/doc/python3-minimal/copyright |
| python3-pip-whl | 24.0+dfsg-1ubuntu1.3 | Apache-2.0, Apache-2.0 OR BSD-2, BSD-2, BSD-3, Expat, ISC, LGPL-2.1+, MPL-2, Python |
| python3-setuptools-whl | 68.1.2-2ubuntu1.3 | see /usr/share/doc/python3-setuptools-whl/copyright |
| python3.12 | 3.12.3-1ubuntu0.19 | see /usr/share/doc/python3.12/copyright |
| python3.12-minimal | 3.12.3-1ubuntu0.19 | see /usr/share/doc/python3.12-minimal/copyright |
| python3.12-venv | 3.12.3-1ubuntu0.19 | see /usr/share/doc/python3.12-venv/copyright |
| readline-common | 8.2-4build1 | GFDL-NIV-1.3+, GPL-2+, GPL-3, GPL-3+, ISC-no-attribution |
| rpcsvc-proto | 1.4.2-0ubuntu7 | BSD-3-clause, GPL-2+-autoconf-exception, GPL-3+-autoconf-exception, MIT, permissive-autoconf-m4, permissive-autoconf-m4-no-warranty, permissive-configure, perm… |
| sed | 4.9-2ubuntu0.24.04.1 | BSD-4-clause-UC, BSL-1, GFDL-NIV-1.3+, GPL-3+, GPL-3+ and ISC, ISC, X11, pcre |
| sensible-utils | 0.0.22 | All-permissive, BSD-2-clause, GPL-2+, configure, installsh |
| sysvinit-utils | 3.08-6ubuntu3 | GPL-2.0, GPL-2.0+, GPL-3.0, LGPL-2.1+ |
| tar | 1.35+dfsg-3ubuntu0.5 | GPL-2+, GPL-3+, GPL-3+ with Bison exception, LGPL-2.1+, LGPL-3+ |
| tzdata | 2026f-0ubuntu0.24.04.1 | ICU, public-domain |
| ubuntu-keyring | 2023.11.28.1 | see /usr/share/doc/ubuntu-keyring/copyright |
| unminimize | 0.2.1 | GPL-2.0+ |
| util-linux | 2.39.3-9ubuntu6.7 | BSD-3-clause, BSD-4-clause, BSLA, GPL-2, GPL-2+, GPL-3+, LGPL, LGPL-2+, LGPL-2.1+, LGPL-3+, MIT, public-domain |
| zlib1g | 1:1.3.dfsg-3.1ubuntu2.3 | Zlib |

## Check it

```sh
docker run --rm --network none --entrypoint /opt/lemma-gate/bin/python lemma-gate \
  /opt/lemma-gate/appliance/sbom.py --compare /opt/lemma-gate/appliance/sbom.cdx.json
```
