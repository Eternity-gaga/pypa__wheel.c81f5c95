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
        """Initialize ELF file parser."""
        self._file = f
        self._file.seek(0)
        
        # Read ELF identification
        e_ident = self._file.read(16)
        if len(e_ident) != 16 or e_ident[:4] != b'\x7fELF':
            raise ELFInvalid("Invalid ELF magic number")
            
        self.ei_class = EIClass(e_ident[4])
        self.ei_data = EIData(e_ident[5])
        
        # Set struct endianness and word size
        endian = '<' if self.ei_data == EIData.Lsb else '>'
        if self.ei_class == EIClass.C32:
            self._fmt = endian + 'I'  # 32-bit
        else:
            self._fmt = endian + 'Q'  # 64-bit
            
        # Read rest of ELF header
        self._file.seek(0)
        if self.ei_class == EIClass.C32:
            self._header = self._read('16xHHIIIIIHHHHHH')
        else:
            self._header = self._read('16xHHIQQQIHHHHHH')

    def _read(self, fmt: str) ->Tuple[int, ...]:
        """Read structured binary data from file."""
        size = struct.calcsize(fmt)
        data = self._file.read(size)
        if len(data) != size:
            raise ELFInvalid("Unexpected EOF")
        return struct.unpack(fmt, data)

    @property
    def interpreter(self) ->Optional[str]:
        """
        The path recorded in the ``PT_INTERP`` section header.
        """
        phoff = self._header[4]  # Program header offset
        phentsize = self._header[9]  # Program header entry size
        phnum = self._header[10]  # Number of program headers
        
        self._file.seek(phoff)
        for _ in range(phnum):
            if self.ei_class == EIClass.C32:
                p_type, p_offset, p_vaddr, p_filesz = self._read('IIII')
            else:
                p_type, _, p_offset, p_vaddr, _, p_filesz = self._read('IIQQQQ')
            
            if p_type == 3:  # PT_INTERP
                self._file.seek(p_offset)
                interpreter = self._file.read(p_filesz)
                return interpreter.rstrip(b'\x00').decode('ascii')
        
        return None
