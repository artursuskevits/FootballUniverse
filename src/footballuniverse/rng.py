"""Independent, named, order-independent RNG streams.

Each stream is derived from ``(world seed, stable hash of its name)``; creating streams in a different order or adding
a new stream never changes the numbers an existing stream produces. States are exported/imported for exact resume.
"""
from __future__ import annotations

import hashlib

import numpy as np


def stable_name_hash(name: str) -> int:
    return int.from_bytes(hashlib.blake2b(name.encode("utf-8"), digest_size=8).digest(), "big")


class RngStreams:
    def __init__(self, seed: int):
        self.seed = int(seed)
        self._streams: dict[str, np.random.Generator] = {}

    def get(self, name: str) -> np.random.Generator:
        g = self._streams.get(name)
        if g is None:
            ss = np.random.SeedSequence(entropy=self.seed, spawn_key=(stable_name_hash(name),))
            g = np.random.Generator(np.random.PCG64(ss))
            self._streams[name] = g
        return g

    def names(self) -> list[str]:
        return sorted(self._streams)

    def export_state(self) -> dict:
        # PCG64 state holds 128-bit ints -> store as strings to stay JSON-safe in every reader
        out = {}
        for name in sorted(self._streams):
            st = self._streams[name].bit_generator.state
            out[name] = {
                "bit_generator": st["bit_generator"],
                "state": {"state": str(st["state"]["state"]), "inc": str(st["state"]["inc"])},
                "has_uint32": int(st["has_uint32"]),
                "uinteger": int(st["uinteger"]),
            }
        return out

    def import_state(self, data: dict) -> None:
        self._streams = {}
        for name, st in data.items():
            g = self.get(name)
            g.bit_generator.state = {
                "bit_generator": st["bit_generator"],
                "state": {"state": int(st["state"]["state"]), "inc": int(st["state"]["inc"])},
                "has_uint32": int(st["has_uint32"]),
                "uinteger": int(st["uinteger"]),
            }
