"""Replay embedded Stage-0 and FL23 diagnostics without USB or disk images."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HERE.parent / "legacy/powerful6700/src"), str(HERE.parent / "legacy/powerful6700/tests")]
from a6700_unlock.device_protocol import request
from a6700_unlock.fl23_package import transaction_reply
from test_native import Machine


def run():
    with tempfile.TemporaryDirectory() as folder, tarfile.open(HERE / "internal/assets/bundle.tar.gz") as bundle:
        def data(name):
            return bundle.extractfile(name).read()

        for scope, recipe_path, prefix in (
            ("base", "powerbox/base-recipe.json", "powerbox/pb_base_"),
            ("fl23", "legacy/fl23/recipe.json", "legacy/fl23/"),
        ):
            r = json.loads(data(recipe_path))
            guard = r["guards"][0]
            sector = bytearray(512)
            sector[56:58] = bytes.fromhex("53ef")
            sector[44:54] = bytes(range(1, 11))
            profile = SimpleNamespace(entries=r["entries"], digest=r["profile_sha256"],
                                      masks=lambda writable_only: [bytes(64)] * len(r["entries"]))
            disk = SimpleNamespace(entries=[guard], data={"devices": r["devices"]})
            nonce = b"n" * 16
            targets = [bytes(512)] * len(profile.entries)
            for name in ("reader", "writer"):
                writing = name == "writer"
                cfg = request(profile, nonce, targets, targets) if writing else request(profile, nonce)
                vm = Machine(disk, data(prefix + name + ".elf"), cfg, [sector])
                reply = vm.run()
                result = transaction_reply(reply, nonce, 0 if writing else len(targets), r)
                diag = result["transaction_failure"]
                assert result["status"] == 1 and result["touched"] == vm.write_count == 0
                assert diag["guard_index"] == 0 and diag["expected_sha256"] == guard["sha256"]
                assert diag["actual_raw_sha256"] == hashlib.sha256(sector).hexdigest()
                normalized = bytearray(sector)
                for offset in guard["ignored_offsets"]:
                    normalized[offset] = 0
                assert diag["actual_sha256"] == hashlib.sha256(normalized).hexdigest()
                filename = Path(folder) / (scope + "-" + name)
                filename.write_bytes(reply)
                filename.with_suffix(".json").write_text(json.dumps(diag))
                print(scope, name, "guard 0", diag["hash_scope"], "writes", vm.write_count, flush=True)
        subprocess.run(["go", "test", "-count=1", "-v", "./internal/reporting", "-run", "^TestEmulatedNativeGuard$"],
                       cwd=HERE, env=dict(os.environ, PBA_NATIVE_FIXTURES=folder), check=True)


if __name__ == "__main__":
    run()
