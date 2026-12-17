"""dlt source package for the Optoscale External API v3."""

from importlib.metadata import version

from dlt_source_optoscale.optoscale import NoCagesError, optoscale_source

__version__ = version("dlt-source-optoscale")
__all__ = ["NoCagesError", "optoscale_source"]
