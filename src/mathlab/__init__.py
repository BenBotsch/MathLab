"""MathLab: agentic mathematical research with a formal verifier as the final authority."""

from mathlab.core.settings import limit_blas_threads

# Here, so that it happens before any module of the package can import NumPy (F-26.27).
limit_blas_threads()

__version__ = "0.1.0"
