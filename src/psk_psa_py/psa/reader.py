from ctypes import sizeof
from pathlib import Path
from typing import BinaryIO, Sequence

from .data import Psa, PsaSectionName
from ..shared.data import Section, PsxBone
from ..shared.helpers import gc_paused, read_types, unpack_types


def _try_fix_cue4parse_issue_103(sequences: Sequence[Psa.Sequence]) -> bool:
    # Detect if the file was exported from CUE4Parse prior to the fix for issue #103.
    # https://github.com/FabianFG/CUE4Parse/issues/103
    # The issue was that the frame_start_index was not being set correctly, and was always being set to the same value
    # as the frame_count.
    # This fix will eventually be deprecated as it is only necessary for files exported prior to the fix.
    if len(sequences) > 0 and sequences[0].frame_start_index == sequences[0].frame_count:
        # Manually set the frame_start_index for each sequence. This assumes that the sequences are in order with
        # no shared frames between sequences (all exporters that I know of do this, so it's a safe assumption).
        frame_start_index = 0
        for i, sequence in enumerate(sequences):
            sequence.frame_start_index = frame_start_index
            frame_start_index += sequence.frame_count
        return True
    return False


def _read(fp: BinaryIO, read_keys: bool) -> tuple[Psa, int, int | None]:
    """
    Reads the PSA sections. If `read_keys` is False, the key sections are skipped.
    Returns the PSA and the file offsets of the keys and scale keys data.
    """
    psa = Psa()
    keys_data_offset = 0
    scale_keys_data_offset = None
    while header := fp.read(sizeof(Section)):
        section = Section.from_buffer_copy(header)
        match section.name:
            case PsaSectionName.ANIMHEAD:
                pass
            case PsaSectionName.BONENAMES:
                read_types(fp, PsxBone, section, psa.bones)
            case PsaSectionName.ANIMINFO:
                sequences: list[Psa.Sequence] = []
                read_types(fp, Psa.Sequence, section, sequences)
                # Try to fix CUE4Parse bug, if necessary.
                _try_fix_cue4parse_issue_103(sequences)
                for sequence in sequences:
                    psa.sequences[sequence.name.decode()] = sequence
            case PsaSectionName.ANIMKEYS:
                keys_data_offset = fp.tell()
                if read_keys:
                    read_types(fp, Psa.Key, section, psa.keys)
                else:
                    fp.seek(section.data_size * section.data_count, 1)
            case PsaSectionName.SCALEKEYS:
                if section.data_count == 0:
                    # An empty SCALEKEYS section is common for exports from FModel, treat it as though it doesn't exist.
                    continue
                scale_keys_data_offset = fp.tell()
                if read_keys:
                    read_types(fp, Psa.ScaleKey, section, psa.scale_keys)
                else:
                    fp.seek(section.data_size * section.data_count, 1)
            case _:
                fp.seek(section.data_size * section.data_count, 1)
                print(f'Unrecognized section in PSA: {section.name!r}')
    return psa, keys_data_offset, scale_keys_data_offset


def read_psa(fp: BinaryIO) -> Psa:
    with gc_paused():
        return _read(fp, read_keys=True)[0]


class PsaReader:
    """
    This class reads the sequences and bone information immediately upon instantiation and holds onto a file handle.

    The keyframe data is not read into memory upon instantiation due to its potentially very large size.

    To read the key data for a particular sequence, call `read_sequence_keys`.
    """

    def __init__(self, fp: BinaryIO):
        self._fp = fp
        self._psa, self._keys_data_offset, self._scale_keys_data_offset = _read(fp, read_keys=False)
    
    @staticmethod
    def from_path(path: str | Path):
        return PsaReader(open(path, 'rb'))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._fp.close()

    @property
    def bones(self):
        return self._psa.bones

    @property
    def sequences(self):
        return self._psa.sequences

    @property
    def has_scale_keys(self) -> bool:
        return self._scale_keys_data_offset is not None

    def read_sequence_keys(self, sequence_name: str) -> list[Psa.Key]:
        """
        Reads and returns the key data for a sequence.

        @param sequence_name: The name of the sequence.
        @return: A list of Psa.Keys.
        """
        return self._read_sequence_keys(Psa.Key, self._keys_data_offset, sequence_name)

    def read_sequence_scale_keys(self, sequence_name: str) -> list[Psa.ScaleKey]:
        """
        Reads and returns the scale key data for a sequence.

        @param sequence_name: The name of the sequence.
        @return: A list of Psa.ScaleKeys.
        """
        if self._scale_keys_data_offset is None:
            # This PSA has no scale keys, return an empty list.
            return []
        return self._read_sequence_keys(Psa.ScaleKey, self._scale_keys_data_offset, sequence_name)

    def _read_sequence_keys(self, data_class, data_offset: int, sequence_name: str) -> list:
        sequence = self._psa.sequences[sequence_name]
        data_size = sizeof(data_class)
        bone_count = len(self._psa.bones)
        data_count = bone_count * sequence.frame_count
        self._fp.seek(data_offset + (sequence.frame_start_index * bone_count * data_size))
        buffer = self._fp.read(data_size * data_count)
        with gc_paused():
            return unpack_types(data_class, buffer, data_size, data_count)


__all__ = [
    'PsaReader',
    'read_psa'
]


def __dir__():
    return __all__
