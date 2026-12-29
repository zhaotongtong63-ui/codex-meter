"""Streaming, read-only support for Codex's .jsonl.zst archives."""
import ctypes as C
import io
import os
from functools import lru_cache
from pathlib import Path


class Block(C.Structure):
    _fields_ = [('buffer', C.c_void_p), ('size', C.c_size_t), ('pos', C.c_size_t)]


@lru_cache(1)
def native():
    # Use the already installed primary runtime. Never load a DLL from the working directory.
    base = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies'
    dll = base / 'native/poppler/Library/bin/libzstd.dll'
    if not dll.is_file():
        raise OSError('Zstandard unavailable')
    lib = C.CDLL(str(dll.resolve()))
    ptr = C.c_void_p
    methods = {'ZSTD_createDStream': (ptr, []),
               'ZSTD_freeDStream': (C.c_size_t, [ptr]),
               'ZSTD_initDStream': (C.c_size_t, [ptr]),
               'ZSTD_isError': (C.c_uint, [C.c_size_t]),
               'ZSTD_decompressStream': (C.c_size_t, [ptr, C.POINTER(Block), C.POINTER(Block)])}
    for name, (rtype, args) in methods.items():
        f = getattr(lib, name)
        f.restype, f.argtypes = rtype, args
    return lib


def _blocks(f):
    lib = native()
    stream = lib.ZSTD_createDStream()
    if not stream:
        raise MemoryError()
    try:
        if lib.ZSTD_isError(lib.ZSTD_initDStream(stream)):
            raise OSError('Zstandard init failed')
        buff = C.create_string_buffer(512 * 1024)
        status = 1
        while chunk := f.read(256 * 1024):
            raw = C.c_char_p(chunk)
            block = Block(C.cast(raw, C.c_void_p), len(chunk), 0)
            while True:
                out = Block(C.addressof(buff), len(buff), 0)
                status = lib.ZSTD_decompressStream(stream, C.byref(out), C.byref(block))
                if lib.ZSTD_isError(status):
                    raise OSError('Corrupt archive')
                if out.pos:
                    yield buff[:out.pos]
                if block.pos == block.size and (out.pos < out.size or not status):
                    break
        if status:
            raise EOFError('Truncated archive')
    finally:
        lib.ZSTD_freeDStream(stream)


def lines(f):
    try:
        from compression import zstd
    except ImportError:
        try:
            import zstandard
        except ImportError:
            rest = bytearray()
            for block in _blocks(f):
                pos = 0
                while (i := block.find(b'\n', pos)) >= 0:
                    if rest:
                        rest.extend(block[pos:i+1])
                        yield bytes(rest)
                        rest.clear()
                    else:
                        yield block[pos:i+1]
                    pos = i + 1
                rest.extend(block[pos:])
            if rest:
                yield bytes(rest)
        else:
            with zstandard.ZstdDecompressor().stream_reader(f, read_across_frames=True) as rd:
                yield from io.BufferedReader(rd, buffer_size=262144)
    else:
        with zstd.open(f, 'rb') as rd:
            yield from rd
