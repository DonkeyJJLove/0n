"""Setuptools hook for building distributable Studio assets."""
from pathlib import Path

from setuptools.command.build_py import build_py


class PublicBuildPy(build_py):
    def run(self):
        public_atlas = Path(self.get_package_dir("lion_studio")) / "data" / "ai_platform_architecture.public.json.gz"
        if not public_atlas.is_file():
            raise RuntimeError(f"Public release asset missing: {public_atlas}")
        # Setuptools may reuse build/lib and bdist staging from an earlier local build.
        # Stop before reusing private content. Operator files are never deleted here.
        private_names = {"ai_platform_architecture.json.gz", "reviewed-preclick-incident.json",
                         "deployment-bindings.local.json", "browser-owner-helper.local.py"}
        stages = (Path(self.build_lib), Path(self.get_finalized_command("bdist").bdist_base))
        for stage in stages:
            if stage.is_dir():
                for path in stage.rglob("*"):
                    if path.name.casefold() in private_names:
                        raise RuntimeError(
                            f"Private file in build output: {path}. Build in a fresh checkout or clean staging directory."
                        )
        super().run()
