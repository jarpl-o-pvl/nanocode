import pathlib
import zlib

_path1 = pathlib.Path(__file__).with_name("repl_comp.b64.part1")
_path2 = pathlib.Path(__file__).with_name("repl_comp.b64.part2")
_data = _path1.read_bytes() + _path2.read_bytes()
_source = zlib.decompress(_data).decode("utf-8")
exec(compile(_source, __file__, "exec"), globals())
