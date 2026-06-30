from setuptools import find_packages, setup

from frappe_growops import __version__ as version


setup(
    name="frappe_growops",
    version=version,
    description="Modular biological operations platform built on Frappe.",
    author="GrowOps Contributors",
    author_email="vs.charan@agrevolution.in",
    packages=find_packages(),
    include_package_data=True,
    zip_safe=False,
    install_requires=[],
)
