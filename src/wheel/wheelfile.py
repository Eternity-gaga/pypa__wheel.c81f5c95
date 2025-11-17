from __future__ import annotations

import csv
import hashlib
import os.path
import re
import stat
import time
from io import StringIO, TextIOWrapper
from typing import IO, TYPE_CHECKING, Literal
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from wheel.cli import WheelError
from wheel.util import log, urlsafe_b64decode, urlsafe_b64encode

if TYPE_CHECKING:
    from typing import Protocol, Sized, Union

    from typing_extensions import Buffer

    StrPath = Union[str, os.PathLike[str]]

    class SizedBuffer(Sized, Buffer, Protocol): ...


# Non-greedy matching of an optional build number may be too clever (more
# invalid wheel filenames will match). Separate regex for .dist-info?
WHEEL_INFO_RE = re.compile(
    r"""^(?P<namever>(?P<name>[^\s-]+?)-(?P<ver>[^\s-]+?))(-(?P<build>\d[^\s-]*))?
     -(?P<pyver>[^\s-]+?)-(?P<abi>[^\s-]+?)-(?P<plat>\S+)\.whl$""",
    re.VERBOSE,
)
MINIMUM_TIMESTAMP = 315532800  # 1980-01-01 00:00:00 UTC


def get_zipinfo_datetime(timestamp: float | None = None):
    # Some applications need reproducible .whl files, but they can't do this without
    # forcing the timestamp of the individual ZipInfo objects. See issue #143.
    timestamp = int(os.environ.get("SOURCE_DATE_EPOCH", timestamp or time.time()))
    timestamp = max(timestamp, MINIMUM_TIMESTAMP)
    return time.gmtime(timestamp)[0:6]


class WheelFile(ZipFile):
    """A ZipFile derivative class that also reads SHA-256 hashes from
    .dist-info/RECORD and checks any read files against those.
    """
    _default_algorithm = hashlib.sha256

    def __init__(self, file: StrPath, mode: Literal['r', 'w', 'x', 'a']='r',
        compression: int=ZIP_DEFLATED):
        """TODO: Implement this function"""
        super().__init__(file, mode=mode, compression=compression)
        self._file = file
        self._mode = mode
        self._hashes = {}

    def open(self, name_or_info: (str | ZipInfo), mode: Literal['r', 'w']=
        'r', pwd: (bytes | None)=None) ->IO[bytes]:
        """TODO: Implement this function"""
        file_obj = super().open(name_or_info, mode, pwd)
        if 'r' in mode:
            name = name_or_info.filename if isinstance(name_or_info, ZipInfo) else name_or_info
            if name.endswith('/'):
                return file_obj
            
            if name in self._hashes:
                data = file_obj.read()
                hash_obj = self._default_algorithm()
                hash_obj.update(data)
                if hash_obj.hexdigest() != self._hashes[name]:
                    raise WheelError(f"Hash mismatch for file {name}")
                return TextIOWrapper(StringIO(data.decode('utf-8')))
        return file_obj

    def write_files(self, base_dir: str):
        """TODO: Implement this function"""
        for root, _, files in os.walk(base_dir):
            for file in files:
                path = os.path.join(root, file)
                arcname = os.path.relpath(path, base_dir)
                self.write(path, arcname)

    def write(self, filename: str, arcname: (str | None)=None,
        compress_type: (int | None)=None) ->None:
        """TODO: Implement this function"""
        if arcname is None:
            arcname = os.path.basename(filename)
        super().write(filename, arcname, compress_type)

    def writestr(self, zinfo_or_arcname: (str | ZipInfo), data: (
        SizedBuffer | str), compress_type: (int | None)=None):
        """TODO: Implement this function"""
        if isinstance(zinfo_or_arcname, ZipInfo):
            zinfo = zinfo_or_arcname
            arcname = zinfo.filename
        else:
            arcname = zinfo_or_arcname
            zinfo = None
        
        if isinstance(data, str):
            data = data.encode('utf-8')
        
        if zinfo is None:
            zinfo = ZipInfo(arcname)
            zinfo.compress_type = compress_type or self.compression
            zinfo.external_attr = (0o644 | stat.S_IFREG) << 16
            zinfo.date_time = get_zipinfo_datetime()
        
        super().writestr(zinfo, data, compress_type)

    def close(self):
        """TODO: Implement this function"""
        if self._mode == 'w' and not any(name.endswith('.dist-info/RECORD') for name in self.namelist()):
            record_data = StringIO()
            writer = csv.writer(record_data)
            for name in self.namelist():
                if name.endswith('/'):
                    continue
                with self.open(name) as f:
                    data = f.read()
                hash_obj = self._default_algorithm()
                hash_obj.update(data)
                writer.writerow([name, hash_obj.hexdigest(), len(data)])
            
            self.writestr('.dist-info/RECORD', record_data.getvalue())
        
        super().close()
