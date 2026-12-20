import gc
from contextlib import contextmanager
from ctypes import Structure, sizeof
from itertools import repeat
from typing import Type, TypeVar, BinaryIO, Sequence
from .data import Section

T = TypeVar('T', bound=Structure)


@contextmanager
def gc_paused():
    """
    Pause the cyclic garbage collector. Parsing allocates hundreds of thousands of objects (none of which form
    reference cycles), which otherwise triggers many pointless collections.
    """
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if was_enabled:
            gc.enable()


def unpack_types(data_class: Type[T], buffer: bytes, data_size: int, data_count: int) -> list[T]:
    """Unpack `data_count` elements spaced `data_size` bytes apart into a list of ctypes Structure instances."""
    if data_count <= 0:
        return []
    return list(map(data_class.from_buffer_copy, repeat(buffer), range(0, data_size * data_count, data_size)))


def read_types(fp: BinaryIO, data_class: Type[T], section: Section, data: list[T]) -> None:
    """Read binary section data into a list of ctypes Structure instances.

    Args:
        fp: File pointer to read from
        data_class: The ctypes.Structure subclass to instantiate
        section: Section header containing data_size and data_count
        data: List to append instances to
    """
    buffer = fp.read(section.data_size * section.data_count)
    data.extend(unpack_types(data_class, buffer, section.data_size, section.data_count))


def write_section(fp: BinaryIO, name: bytes, data_type: Type[Structure] | int | None = None, data: Sequence | None = None):
    """Write a section header followed by its data.

    `data_type` is either a ctypes Structure type or the element size in bytes.
    `data` is a sequence of bytes-like elements (e.g., ctypes Structures or packed `bytes`).
    """
    section = Section(name=name)
    if data_type is not None and data is not None:
        section.data_size = data_type if isinstance(data_type, int) else sizeof(data_type)
        section.data_count = len(data)
    fp.write(section)
    if data:
        fp.write(b''.join(data))


__all__ = ['gc_paused', 'read_types', 'unpack_types', 'write_section']


def __dir__():
    return __all__
