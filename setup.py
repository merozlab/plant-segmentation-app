# Copyright (c) Meta Platforms, Inc. and affiliates.
# All rights reserved.

# This source code is licensed under the license found in the
# LICENSE file in the root directory of this source tree.
import os

from setuptools import find_packages, setup

# Package metadata
NAME = "SAM-3"
VERSION = "1.0"
DESCRIPTION = "SAM 3: Segment Anything in Images and Videos"
URL = "https://github.com/facebookresearch/sam3"
AUTHOR = "Meta AI"
AUTHOR_EMAIL = "segment-anything@meta.com"
LICENSE = "Apache 2.0"

# Read the contents of README file
with open("README.md", "r", encoding="utf-8") as f:
    LONG_DESCRIPTION = f.read()

# Required dependencies (PyTorch will be installed separately via install_pytorch.py)
REQUIRED_PACKAGES = [
    # Core dependencies
    "numpy>=1.26,<2",
    "tqdm>=4.66.1",
    "iopath>=0.1.10",
    "pillow>=9.4.0",
    "timm>=1.0.17",
    "ftfy==6.1.1",
    "regex",
    "huggingface_hub",
    "typing_extensions",
]

print("📦 Installing base SAM-3 dependencies...")
print("⚠️  Note: PyTorch is not included in base installation.")
print("🚀 After installation, run 'python install_pytorch.py' to install PyTorch with optimal CUDA support.")
print("   This ensures the best GPU compatibility for your system.\n")

EXTRA_PACKAGES = {
    "notebooks": [
        "matplotlib>=3.9.1",
        "jupyter>=1.0.0",
        "opencv-python>=4.7.0",
        "eva-decord>=0.6.1",
    ],
    "interactive-demo": [
        "Flask>=3.0.3",
        "Flask-Cors>=5.0.0",
        "av>=13.0.0",
        "dataclasses-json>=0.6.7",
        "eva-decord>=0.6.1",
        "gunicorn>=23.0.0",
        "imagesize>=1.4.1",
        "pycocotools>=2.0.8",
        "strawberry-graphql>=0.243.0",
        "opencv-python>=4.7.0",
    ],
    "dev": [
        "black==24.2.0",
        "usort==1.0.2",
        "ufmt==2.0.0b2",
        "fvcore>=0.1.5.post20221221",
        "pandas>=2.2.2",
        "scikit-image>=0.24.0",
        "tensorboard>=2.17.0",
        "pycocotools>=2.0.8",
        "tensordict>=0.6.0",
        "opencv-python>=4.7.0",
        "submitit>=1.5.1",
    ],
}

# SAM3 uses pure Python/Triton instead of custom CUDA extensions - no build step needed
cmdclass = {}


# Setup configuration
setup(
    name=NAME,
    version=VERSION,
    description=DESCRIPTION,
    long_description=LONG_DESCRIPTION,
    long_description_content_type="text/markdown",
    url=URL,
    author=AUTHOR,
    author_email=AUTHOR_EMAIL,
    license=LICENSE,
    packages=find_packages(exclude="notebooks"),
    include_package_data=True,
    install_requires=REQUIRED_PACKAGES,
    extras_require=EXTRA_PACKAGES,
    python_requires=">=3.10.0",
    cmdclass=cmdclass,
)
