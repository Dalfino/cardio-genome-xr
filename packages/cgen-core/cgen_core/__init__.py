"""cgen-core — CardioGenome XR shared package.

Everything cross-cutting (config, audit, auth, model registry, FHIR builders,
cache) is defined exactly once, here. Services must import from this package
rather than reimplementing conventions.
"""

__version__ = "0.1.0"
