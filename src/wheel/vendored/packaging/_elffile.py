"""
ELF file parser.

This provides a class ``ELFFile`` that parses an ELF executable in a similar
interface to ``ZipFile``. Only the read interface is implemented.

Based on: https://gist.github.com/lyssdod/f51579ae8d93c8657a5564aefc2ffbca
ELF header: https://refspecs.linuxfoundation.org/elf/gabi4+/ch4.eheader.html
"""

import enum
import os
import struct
from typing import IO, Optional, Tuple


class ELFInvalid(ValueError):
    pass


class EIClass(enum.IntEnum):
    C32 = 1
    C64 = 2


class EIData(enum.IntEnum):
    Lsb = 1
    Msb = 2


class EMachine(enum.IntEnum):
    I386 = 3
    S390 = 22
    Arm = 40
    X8664 = 62
    AArc64 = 183


class ELFFile:
    """
    Representation of an ELF executable.
    """

    def __init__(self, f: IO[bytes]) ->None:
        """TODO: Implement this function"""
        self._f = f
        # Read ELF identification
        e_ident = f.read(16)
        if len(e_ident) != 16 or e_ident[:4] != b'\x7fELF':
            raise ELFInvalid("Invalid ELF magic number")
    
        # Parse class (32/64 bit)
        ei_class = EIClass(e_ident[4])
        if ei_class == EIClass.C32:
            self._elf_fmt = "<I"  # 32-bit little-endian
            self._p_fmt = "<IIIIIIII"
            self._p_idx = (0, 1, 2)  # p_type, p_offset, p_filesz indices
        elif ei_class == EIClass.C64:
            self._elf_fmt = "<Q"  # 64-bit little-endian
            self._p_fmt = "<IIQQQQQQ"
            self._p_idx = (0, 2, 3)  # p_type, p_offset, p_filesz indices
        else:
            raise ELFInvalid(f"Invalid ELF class: {ei_class}")
    
        # Parse endianness
        ei_data = EIData(e_ident[5])
        if ei_data == EIData.Lsb:
            self._elf_fmt = "<" + self._elf_fmt[1:]
            self._p_fmt = "<" + self._p_fmt[1:]
        elif ei_data == EIData.Msb:
            self._elf_fmt = ">" + self._elf_fmt[1:]
            self._p_fmt = ">" + self._p_fmt[1:]
        else:
            raise ELFInvalid(f"Invalid ELF data encoding: {ei_data}")
    
        # Read rest of header
        f.seek(16)
        try:
            (self._e_type,
             self._e_machine,
             self._e_version,
             self._e_entry,
             self._e_phoff,
             self._e_shoff,
             self._e_flags,
             self._e_ehsize,
             self._e_phentsize,
             self._e_phnum,
             self._e_shentsize,
             self._e_shnum,
             self._e_shstrndx) = self._read(self._elf_fmt[0] + "HHIIIIIHHHHHH")
        except struct.error as e:
            raise ELFInvalid(f"Invalid ELF header: {e}")
    
        # Validate machine type
        try:
            EMachine(self._e_machine)
        except ValueError:
            raise ELFInvalid(f"Unsupported machine type: {self._e_machine}")

    def _read(self, fmt: str) -> Tuple[int, ...]:
        return struct.unpack(fmt, self._f.read(struct.calcsize(fmt)))

    @property
    def interpreter(self) -> Optional[str]:
        """
        The path recorded in the ``PT_INTERP`` section header.
        """
        for index in range(self._e_phnum):
            self._f.seek(self._e_phoff + self._e_phentsize * index)
            try:
                data = self._read(self._p_fmt)
            except struct.error:
                continue
            if data[self._p_idx[0]] != 3:  # Not PT_INTERP.
                continue
            self._f.seek(data[self._p_idx[1]])
            return os.fsdecode(self._f.read(data[self._p_idx[2]])).strip("\0")
        return None
