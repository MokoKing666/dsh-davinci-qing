#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PEP 420 namespace package setup for cli-anything-davinci-resolve."""

from pathlib import Path
from setuptools import find_namespace_packages, setup

HERE = Path(__file__).resolve().parent
README = (HERE / "cli_anything" / "davinci_resolve" / "README.md").read_text(encoding="utf-8") \
    if (HERE / "cli_anything" / "davinci_resolve" / "README.md").is_file() else ""

setup(
    name="cli-anything-davinci-resolve",
    version="2.0.0",
    description="CLI-Anything harness for DaVinci Resolve Studio (companion to dsh-davinci-qing).",
    long_description=README,
    long_description_content_type="text/markdown",
    license="LicenseRef-MITNC-1.0",
    python_requires=">=3.10",
    packages=find_namespace_packages(include=["cli_anything.*"]),
    include_package_data=True,
    install_requires=[
        "click>=8.0",
        "prompt-toolkit>=3.0",
    ],
    extras_require={
        "image": ["Pillow>=10.0"],
    },
    entry_points={
        "console_scripts": [
            "cli-anything-davinci-resolve=cli_anything.davinci_resolve.davinci_resolve_cli:main",
            "dsh-qing=cli_anything.davinci_resolve.davinci_resolve_cli:main",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Environment :: Console",
        "Intended Audience :: Developers",
        "License :: Other/Proprietary License",
        "Programming Language :: Python :: 3",
    ],
)
