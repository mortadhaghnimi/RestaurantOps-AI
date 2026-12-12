"""Computer vision inference and tracking."""

# Keep package import light — InferencePipeline pulls OpenCV/torch.
__all__ = ["InferencePipeline"]


def __getattr__(name: str):
    if name == "InferencePipeline":
        from restaurantops.cv.pipeline import InferencePipeline

        return InferencePipeline
    raise AttributeError(name)
