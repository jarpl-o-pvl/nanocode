import base64
import pathlib
import zlib

_path = pathlib.Path(__file__).with_name("repl_comp.b64")
_data = _path.read_bytes().strip()
try:
    _source = zlib.decompress(_data).decode("utf-8")
except Exception:
    _data = _data + b"=" * ((-len(_data)) % 4)
    _source = zlib.decompress(base64.b64decode(_data)).decode("utf-8")
exec(compile(_source, __file__, "exec"), globals())
