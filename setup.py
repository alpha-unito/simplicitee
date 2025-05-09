# filepath: /Users/lorenzobrescia/Documents/gits/simplicitee/setup.py
from setuptools import setup, find_packages

setup(
    name='stee',
    version='1.0.0',
    packages=find_packages(),
    include_package_data=True,
    install_requires=[
        'click',
    ],
    entry_points={
        'console_scripts': [
            'stee=stee.cli:stee',
        ],
    },
)