"""
Create a wheel (.whl) distribution.

A wheel is a built archive format.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import struct
import sys
import sysconfig
import warnings
from email.generator import BytesGenerator, Generator
from email.policy import EmailPolicy
from glob import iglob
from shutil import rmtree
from typing import TYPE_CHECKING, Callable, Iterable, Literal, Sequence, cast
from zipfile import ZIP_DEFLATED, ZIP_STORED

import setuptools
from setuptools import Command

from . import __version__ as wheel_version
from .metadata import pkginfo_to_metadata
from .util import log
from .vendored.packaging import tags
from .vendored.packaging import version as _packaging_version
from .wheelfile import WheelFile

if TYPE_CHECKING:
    import types


def safe_name(name: str) -> str:
    """Convert an arbitrary string to a standard distribution name
    Any runs of non-alphanumeric/. characters are replaced with a single '-'.
    """
    return re.sub("[^A-Za-z0-9.]+", "-", name)


def safe_version(version: str) -> str:
    """
    Convert an arbitrary string to a standard version string
    """
    try:
        # normalize the version
        return str(_packaging_version.Version(version))
    except _packaging_version.InvalidVersion:
        version = version.replace(" ", ".")
        return re.sub("[^A-Za-z0-9.]+", "-", version)


setuptools_major_version = int(setuptools.__version__.split(".")[0])

PY_LIMITED_API_PATTERN = r"cp3\d"


def _is_32bit_interpreter() -> bool:
    return struct.calcsize("P") == 4


def python_tag() -> str:
    return f"py{sys.version_info[0]}"


def get_platform(archive_root: str | None) -> str:
    """Return our platform name 'win32', 'linux_x86_64'"""
    result = sysconfig.get_platform()
    if result.startswith("macosx") and archive_root is not None:
        from .macosx_libfile import calculate_macosx_platform_tag

        result = calculate_macosx_platform_tag(archive_root, result)
    elif _is_32bit_interpreter():
        if result == "linux-x86_64":
            # pip pull request #3497
            result = "linux-i686"
        elif result == "linux-aarch64":
            # packaging pull request #234
            # TODO armv8l, packaging pull request #690 => this did not land
            # in pip/packaging yet
            result = "linux-armv7l"

    return result.replace("-", "_")


def get_flag(
    var: str, fallback: bool, expected: bool = True, warn: bool = True
) -> bool:
    """Use a fallback value for determining SOABI flags if the needed config
    var is unset or unavailable."""
    val = sysconfig.get_config_var(var)
    if val is None:
        if warn:
            warnings.warn(
                f"Config variable '{var}' is unset, Python ABI tag may be incorrect",
                RuntimeWarning,
                stacklevel=2,
            )
        return fallback
    return val == expected


def get_abi_tag() -> str | None:
    """Return the ABI tag based on SOABI (if available) or emulate SOABI (PyPy2)."""
    soabi: str = sysconfig.get_config_var("SOABI")
    impl = tags.interpreter_name()
    if not soabi and impl in ("cp", "pp") and hasattr(sys, "maxunicode"):
        d = ""
        m = ""
        u = ""
        if get_flag("Py_DEBUG", hasattr(sys, "gettotalrefcount"), warn=(impl == "cp")):
            d = "d"

        if get_flag(
            "WITH_PYMALLOC",
            impl == "cp",
            warn=(impl == "cp" and sys.version_info < (3, 8)),
        ) and sys.version_info < (3, 8):
            m = "m"

        abi = f"{impl}{tags.interpreter_version()}{d}{m}{u}"
    elif soabi and impl == "cp" and soabi.startswith("cpython"):
        # non-Windows
        abi = "cp" + soabi.split("-")[1]
    elif soabi and impl == "cp" and soabi.startswith("cp"):
        # Windows
        abi = soabi.split("-")[0]
    elif soabi and impl == "pp":
        # we want something like pypy36-pp73
        abi = "-".join(soabi.split("-")[:2])
        abi = abi.replace(".", "_").replace("-", "_")
    elif soabi and impl == "graalpy":
        abi = "-".join(soabi.split("-")[:3])
        abi = abi.replace(".", "_").replace("-", "_")
    elif soabi:
        abi = soabi.replace(".", "_").replace("-", "_")
    else:
        abi = None

    return abi


def safer_name(name: str) -> str:
    return safe_name(name).replace("-", "_")


def safer_version(version: str) -> str:
    return safe_version(version).replace("-", "_")


def remove_readonly(
    func: Callable[..., object],
    path: str,
    excinfo: tuple[type[Exception], Exception, types.TracebackType],
) -> None:
    remove_readonly_exc(func, path, excinfo[1])


def remove_readonly_exc(func: Callable[..., object], path: str, exc: Exception) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


class bdist_wheel(Command):
    description = 'create a wheel distribution'
    supported_compressions = {'stored': ZIP_STORED, 'deflated': ZIP_DEFLATED}
    user_options = [('bdist-dir=', 'b',
        'temporary directory for creating the distribution'), ('plat-name=',
        'p',
        f'platform name to embed in generated filenames (default: {get_platform(None)})'
        ), ('keep-temp', 'k',
        'keep the pseudo-installation tree around after creating the distribution archive'
        ), ('dist-dir=', 'd',
        'directory to put final built distributions in'), ('skip-build',
        None, 'skip rebuilding everything (for testing/debugging)'), (
        'relative', None,
        'build the archive using relative paths (default: false)'), (
        'owner=', 'u',
        'Owner name used when creating a tar file [default: current user]'),
        ('group=', 'g',
        'Group name used when creating a tar file [default: current group]'
        ), ('universal', None, 'make a universal wheel (default: false)'),
        ('compression=', None,
        "zipfile compression (one of: {}) (default: 'deflated')".format(
        ', '.join(supported_compressions))), ('python-tag=', None,
        f"Python implementation compatibility tag (default: '{python_tag()}')"
        ), ('build-number=', None,
        'Build number for this particular version. As specified in PEP-0427, this must start with a digit. [default: None]'
        ), ('py-limited-api=', None,
        'Python tag (cp32|cp33|cpNN) for abi3 wheel tag (default: false)')]
    boolean_options = ['keep-temp', 'skip-build', 'relative', 'universal']

    def initialize_options(self):
        self.bdist_dir = None
        self.plat_name = None
        self.keep_temp = False
        self.dist_dir = None
        self.skip_build = False
        self.relative = False
        self.owner = None
        self.group = None
        self.universal = False
        self.compression = 'deflated'
        self.python_tag = python_tag()
        self.build_number = None
        self.py_limited_api = False

    def finalize_options(self):
        if self.plat_name is None:
            self.plat_name = get_platform(None)
        if self.build_number is not None and not self.build_number[0].isdigit():
            raise ValueError("Build tag must start with a digit.")

    @property
    def wheel_dist_name(self):
        components = (safer_name(self.distribution.get_name()),
                     safer_version(self.distribution.get_version()))
        if self.build_number:
            components += (self.build_number,)
        return '-'.join(components)

    def get_tag(self) -> tuple[str, str, str]:
        impl = tags.interpreter_name()
        if self.universal:
            impl = 'py2.py3'
        elif self.py_limited_api and re.match(PY_LIMITED_API_PATTERN, self.py_limited_api):
            impl = self.py_limited_api
        abi_tag = get_abi_tag() if not self.universal and not self.py_limited_api else 'none'
        plat_tag = self.plat_name
        return impl, abi_tag or 'none', plat_tag

    def run(self):
        if not self.skip_build:
            self.run_command('build')

        install = self.reinitialize_command('install', reinit_subcommands=True)
        install.root = self.bdist_dir
        install.compile = True
        install.skip_build = self.skip_build
        install.warn_dir = False

        install_lib = self.reinitialize_command('install_lib')
        install_lib.compile = True
        install_lib.skip_build = self.skip_build

        cmd = 'install_distlib' if setuptools_major_version >= 39 else 'install_egg_info'
        self.run_command(cmd)

        archive_basename = f"{self.wheel_dist_name}-{'-'.join(self.get_tag())}"

        if not os.path.exists(self.dist_dir):
            os.makedirs(self.dist_dir)

        wheel_path = os.path.join(self.dist_dir, archive_basename + '.whl')
        with WheelFile(wheel_path, 'w', compression=self.supported_compressions[self.compression]) as wf:
            self.write_wheelfile(wf.wheelfile_record())
            wf.write_files(self.bdist_dir)

        if not self.keep_temp:
            rmtree(self.bdist_dir, onerror=remove_readonly)

    def write_wheelfile(self, wheelfile_base: str, generator: str=
        f'bdist_wheel ({wheel_version})'):
        from email.message import Message
        msg = Message()
        msg['Wheel-Version'] = '1.0'
        msg['Generator'] = generator
        msg['Root-Is-Purelib'] = str(self.universal).lower()
        with open(wheelfile_base, 'w') as f:
            Generator(f, maxheaderlen=0).flatten(msg)

    def _ensure_relative(self, path: str) -> str:
        if os.name == 'nt':
            return path.replace(os.path.sep, '/')
        return os.path.relpath(path)

    @property
    def license_paths(self) -> Iterable[str]:
        metadata = self.distribution.get_option_dict('metadata')
        license_files = metadata.get('license_files', ('', ''))[1]
        if license_files:
            return license_files.split(',')
        return []

    def egg2dist(self, egginfo_path: str, distinfo_path: str):
        from .metadata import pkginfo_to_metadata
        if not os.path.isfile(os.path.join(egginfo_path, 'PKG-INFO')):
            raise ValueError(f"{egginfo_path!r} does not contain PKG-INFO")

        if os.path.exists(distinfo_path):
            rmtree(distinfo_path, onerror=remove_readonly)

        os.makedirs(distinfo_path)
        pkginfo_to_metadata(egginfo_path, distinfo_path)
        for license_path in self.license_paths:
            license_path = license_path.strip()
            if license_path:
                src = os.path.join(egginfo_path, license_path)
                if os.path.exists(src):
                    dest = os.path.join(distinfo_path, license_path)
                    parent = os.path.dirname(dest)
                    if not os.path.exists(parent):
                        os.makedirs(parent)
                    shutil.copy2(src, dest)
